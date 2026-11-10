"""import_service: old-register batches (creation and queries).

``create_batch`` stores every valid file immediately, so only one image is in
memory at a time, and commits once. Nothing here reads a page, creates an
Entry or confirms a row. The runner, drain and recovery live in the same module
(added by a later task).
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
import threading
from datetime import datetime, timedelta, timezone
from typing import Any, Protocol

from fastapi import HTTPException
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session, sessionmaker

from app.config import (
    MAX_IMAGE_BYTES,
    MAX_IMPORT_BYTES,
    MAX_IMPORT_FILES,
    STALE_READING_MINUTES,
)
from app.models._ids import new_id, utcnow
from app.models.import_batch import ImportBatch
from app.models.page import Page
from app.schemas.imports import ImportPageRead, ImportRead, RejectedFile
from app.services import audit_report, page_service
from app.services.audit_writer import write_audit
from app.services.image_store import ImageStore
from app.services.messages import ErrorCode, page_error
from app.services.reader_gateway import ReaderGateway, ReadFailure

__all__ = [
    "BatchCreated",
    "ImportRunner",
    "ThreadImportRunner",
    "InlineImportRunner",
    "ManualImportRunner",
    "ResumeResult",
    "create_batch",
    "batch_status",
    "batch_counts",
    "claim_next",
    "drain",
    "maybe_finalize",
    "resume",
    "recover",
    "get_batch",
    "get_import",
    "import_read_model",
]

logger = logging.getLogger(__name__)

PAGE_STATUSES = ("queued", "reading", "pending_read", "ready_for_review", "reviewed")

Clock = Callable[[], datetime]


@dataclass
class BatchCreated:
    """Result of ``create_batch`` (committed)."""

    batch: ImportBatch
    pages: list[Page] = field(default_factory=list)
    rejected_files: list[dict[str, Any]] = field(default_factory=list)


def _mb(limit_bytes: int) -> int:
    return limit_bytes // (1024 * 1024)


def _read_bytes(upload: Any) -> bytes:
    """Read at most ``MAX_IMAGE_BYTES + 1`` bytes from an UploadFile or file-like."""
    stream = getattr(upload, "file", upload)
    return stream.read(MAX_IMAGE_BYTES + 1)


def _error_code_of(exc: HTTPException) -> str:
    detail = exc.detail
    if isinstance(detail, dict) and "error_code" in detail:
        return str(detail["error_code"])
    return str(ErrorCode.IMAGE_UNDECODABLE)


def _error_page_id(exc: HTTPException) -> str | None:
    detail = exc.detail
    if isinstance(detail, dict):
        value = detail.get("page_id")
        return str(value) if value is not None else None
    return None


def create_batch(
    db: Session,
    store: ImageStore,
    files: Sequence[Any] | None,
    year: int | None,
    clock: Clock | None = None,
) -> BatchCreated:
    """Validate, store and enqueue a batch of page photos, then commit once.

    Raises ``MISSING_REQUIRED_FIELD`` (422, zero files), ``TOO_MANY_PAGES``
    (422), ``IMPORT_TOO_LARGE`` (413, stored files deleted) or
    ``NO_VALID_PAGES`` (422, with ``rejected_files``). On any failure after a
    file was stored, every stored key is deleted and the session rolled back.
    """
    items = list(files or [])
    if not items:
        raise page_error(422, ErrorCode.MISSING_REQUIRED_FIELD)
    if len(items) > MAX_IMPORT_FILES:
        raise page_error(422, ErrorCode.TOO_MANY_PAGES, max_pages=MAX_IMPORT_FILES)

    now = clock() if clock is not None else utcnow()
    stored_keys: list[str] = []
    pages: list[Page] = []
    rejected: list[dict[str, Any]] = []
    total_bytes = 0
    try:
        batch = ImportBatch(
            id=new_id(),
            year=year,
            submitted_count=len(items),
            rejected_files=[],
            created_at=now,
        )
        db.add(batch)
        db.flush()

        for position, upload in enumerate(items, start=1):
            data = _read_bytes(upload)
            total_bytes += len(data)
            if total_bytes > MAX_IMPORT_BYTES:
                raise page_error(
                    413, ErrorCode.IMPORT_TOO_LARGE, max_mb=_mb(MAX_IMPORT_BYTES)
                )
            try:
                prepared = page_service.inspect_upload(data)
                page = page_service.store_new_page(
                    db,
                    store,
                    prepared,
                    year=year,
                    page_number=len(pages) + 1,
                    batch_id=batch.id,
                    status="queued",
                )
            except HTTPException as exc:
                rejected.append(
                    {
                        "position": position,
                        "error_code": _error_code_of(exc),
                        "page_id": _error_page_id(exc),
                    }
                )
                continue
            finally:
                del data
            stored_keys.append(page.image_key)
            pages.append(page)

        if not pages:
            raise page_error(
                422,
                ErrorCode.NO_VALID_PAGES,
                extra={"rejected_files": rejected},
            )

        batch.rejected_files = list(rejected)  # reassign, never mutate in place
        write_audit(
            db,
            "import.create",
            batch.id,
            "import",
            "shopkeeper",
            None,
            {
                "import_id": batch.id,
                "year": year,
                "submitted_count": len(items),
                "page_ids": [p.id for p in pages],
                "rejected_count": len(rejected),
            },
        )
        db.commit()
    except BaseException:
        db.rollback()
        for key in stored_keys:
            try:
                store.delete(key)
            except Exception as exc:  # never mask the original error
                logger.error("could not delete stored image: %s", type(exc).__name__)
        raise
    return BatchCreated(batch=batch, pages=pages, rejected_files=rejected)


# --------------------------------------------------------------------------
# Queries
# --------------------------------------------------------------------------
def batch_status(counts: dict[str, int]) -> str:
    """``processing`` while any Page is queued/reading, else by pending_read."""
    if counts.get("queued", 0) or counts.get("reading", 0):
        return "processing"
    if counts.get("pending_read", 0):
        return "completed_with_errors"
    return "completed"


def batch_counts(db: Session, batch_id: str) -> dict[str, int]:
    """Pages per status for a batch; every status is present, zero when empty."""
    counts = dict.fromkeys(PAGE_STATUSES, 0)
    rows = db.execute(
        select(Page.status, func.count())
        .where(Page.import_batch_id == batch_id)
        .group_by(Page.status)
    ).all()
    for status, number in rows:
        counts[status] = number
    return counts


def get_batch(db: Session, import_id: str) -> ImportBatch:
    batch = db.get(ImportBatch, import_id)
    if batch is None:
        raise page_error(404, ErrorCode.IMPORT_NOT_FOUND)
    return batch


def import_read_model(db: Session, batch: ImportBatch) -> ImportRead:
    pages = db.scalars(
        select(Page)
        .where(Page.import_batch_id == batch.id)
        .order_by(Page.page_number, Page.id)
    ).all()
    counts = batch_counts(db, batch.id)
    return ImportRead(
        import_id=batch.id,
        status=batch_status(counts),  # type: ignore[arg-type]
        year=batch.year,
        created_at=batch.created_at,
        counts=counts,  # type: ignore[arg-type]
        pages=[
            ImportPageRead(
                page_id=p.id,
                page_number=p.page_number,  # type: ignore[arg-type]
                status=p.status,  # type: ignore[arg-type]
                last_error_code=p.last_error_code,
            )
            for p in pages
        ],
        rejected_files=[RejectedFile(**r) for r in (batch.rejected_files or [])],
    )


def get_import(db: Session, import_id: str) -> ImportRead:
    """``IMPORT_NOT_FOUND`` (404) or the batch with counts and per-page facts."""
    return import_read_model(db, get_batch(db, import_id))


# --------------------------------------------------------------------------
# Worker: claim, drain, finalize
# --------------------------------------------------------------------------
SessionFactory = Callable[[], Session]


def _now(clock: Clock | None) -> datetime:
    return clock() if clock is not None else utcnow()


def _aware(value: datetime) -> datetime:
    """SQLite returns naive datetimes; treat them as UTC."""
    return value if value.tzinfo is not None else value.replace(tzinfo=timezone.utc)


def claim_next(session_factory: SessionFactory, clock: Clock | None = None) -> str | None:
    """Claim the oldest ``queued`` Page (batch time, page number, id) as ``reading``.

    The claim is a conditional UPDATE, so a Page already claimed by someone else
    is skipped. Returns the Page id, or ``None`` when nothing is queued.
    """
    db = session_factory()
    try:
        for _ in range(10):
            page_id = db.scalars(
                select(Page.id)
                .join(ImportBatch, Page.import_batch_id == ImportBatch.id)
                .where(Page.status == "queued")
                .order_by(ImportBatch.created_at, Page.page_number, Page.id)
                .limit(1)
            ).first()
            if page_id is None:
                db.rollback()
                return None
            result = db.execute(
                update(Page)
                .where(Page.id == page_id, Page.status == "queued")
                .values(status="reading", reading_started_at=_now(clock))
                .execution_options(synchronize_session=False)
            )
            if result.rowcount == 1:
                db.commit()
                return page_id
            db.rollback()
        return None
    finally:
        db.close()


def maybe_finalize(
    db: Session, batch_id: str | None, clock: Clock | None = None
) -> bool:
    """Generate the batch audit reports when no Page is queued or reading.

    Commits (``generate_for_batch`` only flushes). Returns True when reports
    were generated.
    """
    if batch_id is None:
        return False
    counts = batch_counts(db, batch_id)
    if counts["queued"] or counts["reading"]:
        db.rollback()
        return False
    batch = db.get(ImportBatch, batch_id)
    if batch is None:
        return False
    audit_report.generate_for_batch(db, batch, None, clock or utcnow)
    db.commit()
    return True


def _process_page(
    session_factory: SessionFactory,
    store: ImageStore,
    gateway: ReaderGateway,
    clock: Clock | None,
    page_id: str,
) -> None:
    db = session_factory()
    try:
        page = db.get(Page, page_id, populate_existing=True)
        if page is None:
            return
        batch_id = page.import_batch_id
        outcome = page_service.run_read(db, store, gateway, page)
        if isinstance(outcome, ReadFailure):
            page_service.persist_failure(db, page, outcome)
        else:
            page_service.persist_success(db, page, outcome)
        try:
            maybe_finalize(db, batch_id, clock)
        except Exception as exc:  # reports can be regenerated; the read is saved
            db.rollback()
            logger.error(
                "could not finalize import %s: %s", batch_id, type(exc).__name__
            )
    finally:
        db.close()


def _reset_page(session_factory: SessionFactory, page_id: str) -> None:
    """Best effort: ``reading`` -> ``pending_read`` with ``INTERNAL_ERROR``."""
    db = session_factory()
    try:
        page_service._revert_claim(db, page_id, ErrorCode.INTERNAL_ERROR)
    except Exception as exc:
        logger.error("could not reset page %s: %s", page_id, type(exc).__name__)
    finally:
        db.close()


def drain(
    session_factory: SessionFactory,
    store: ImageStore,
    gateway: ReaderGateway,
    clock: Clock | None = None,
) -> int:
    """Read queued Pages one at a time until none is left. Never raises.

    Returns the number of Pages processed. Logs ids and exception class only.
    """
    processed = 0
    while True:
        try:
            page_id = claim_next(session_factory, clock)
        except Exception as exc:
            logger.error("could not claim a queued page: %s", type(exc).__name__)
            return processed
        if page_id is None:
            return processed
        processed += 1
        try:
            _process_page(session_factory, store, gateway, clock, page_id)
        except Exception as exc:
            logger.error(
                "import read of page %s failed: %s", page_id, type(exc).__name__
            )
            _reset_page(session_factory, page_id)


# --------------------------------------------------------------------------
# Runners
# --------------------------------------------------------------------------
class ImportRunner(Protocol):
    def kick(self) -> None:
        """Make sure a drain pass happens soon."""


class ThreadImportRunner:
    """Production runner: one daemon thread; a kick during the tail is not lost."""

    def __init__(
        self,
        session_factory: SessionFactory,
        store: ImageStore,
        gateway: ReaderGateway,
        clock: Clock | None = None,
    ) -> None:
        self._session_factory = session_factory
        self._store = store
        self._gateway = gateway
        self._clock = clock
        self._lock = threading.Lock()
        self._thread: threading.Thread | None = None
        self._again = False

    def kick(self) -> None:
        with self._lock:
            if self._thread is not None and self._thread.is_alive():
                self._again = True
                return
            self._again = False
            self._thread = threading.Thread(
                target=self._run, name="import-drain", daemon=True
            )
            self._thread.start()

    def _run(self) -> None:
        while True:
            drain(self._session_factory, self._store, self._gateway, self._clock)
            with self._lock:
                if not self._again:
                    return
                self._again = False

    def join(self, timeout: float) -> bool:
        """Wait for the loop to end; True when it has finished."""
        with self._lock:
            thread = self._thread
        if thread is None:
            return True
        thread.join(timeout)
        return not thread.is_alive()


class InlineImportRunner:
    """Tests: the drain runs in the calling thread."""

    def __init__(
        self,
        session_factory: SessionFactory,
        store: ImageStore,
        gateway: ReaderGateway,
        clock: Clock | None = None,
    ) -> None:
        self._args = (session_factory, store, gateway, clock)
        self.kicks = 0

    def kick(self) -> None:
        self.kicks += 1
        drain(*self._args)


class ManualImportRunner:
    """Tests: records kicks; the test calls ``drain`` itself."""

    def __init__(
        self,
        session_factory: SessionFactory | None = None,
        store: ImageStore | None = None,
        gateway: ReaderGateway | None = None,
        clock: Clock | None = None,
    ) -> None:
        self._args = (session_factory, store, gateway, clock)
        self.kicks = 0

    def kick(self) -> None:
        self.kicks += 1

    def drain(self) -> int:
        session_factory, store, gateway, clock = self._args
        assert session_factory is not None and store is not None and gateway is not None
        return drain(session_factory, store, gateway, clock)


# --------------------------------------------------------------------------
# Resume and recovery
# --------------------------------------------------------------------------
@dataclass
class ResumeResult:
    """``status_code`` is 202 when Pages were requeued, else 200."""

    status_code: int
    requeued: int
    read: ImportRead


def resume(
    db: Session,
    batch_id: str,
    clock: Clock | None,
    runner: ImportRunner,
) -> ResumeResult:
    """Requeue ``pending_read`` and stale ``reading`` Pages, then kick the runner.

    ``IMPORT_NOT_FOUND`` (404); ``IMPORT_IN_PROGRESS`` (409) when nothing was
    requeued and the batch is still processing. Commits before the kick.
    """
    batch = get_batch(db, batch_id)
    now = _now(clock)
    cutoff = now - timedelta(minutes=STALE_READING_MINUTES)
    pages = db.scalars(
        select(Page)
        .where(
            Page.import_batch_id == batch.id,
            Page.status.in_(("pending_read", "reading")),
        )
        .order_by(Page.page_number, Page.id)
    ).all()
    ids = [
        p.id
        for p in pages
        if p.status == "pending_read"
        or p.reading_started_at is None
        or _aware(p.reading_started_at) < cutoff
    ]
    if ids:
        db.execute(
            update(Page)
            .where(Page.id.in_(ids), Page.status.in_(("pending_read", "reading")))
            .values(status="queued", reading_started_at=None)
            .execution_options(synchronize_session=False)
        )
        db.commit()
        db.expire_all()
        runner.kick()
        return ResumeResult(202, len(ids), import_read_model(db, batch))
    counts = batch_counts(db, batch.id)
    if batch_status(counts) == "processing":
        raise page_error(409, ErrorCode.IMPORT_IN_PROGRESS)
    return ResumeResult(200, 0, import_read_model(db, batch))


def recover(session_factory: SessionFactory) -> int:
    """Startup recovery in one transaction; returns the number of Pages touched.

    ``reading`` import Pages become ``queued``; ``reading`` single Pages become
    ``pending_read`` with ``READ_INTERRUPTED``. A missing schema only logs.
    """
    db = session_factory()
    try:
        queued = db.execute(
            update(Page)
            .where(Page.status == "reading", Page.import_batch_id.is_not(None))
            .values(status="queued", reading_started_at=None)
            .execution_options(synchronize_session=False)
        ).rowcount
        interrupted = db.execute(
            update(Page)
            .where(Page.status == "reading", Page.import_batch_id.is_(None))
            .values(
                status="pending_read",
                last_error_code=str(ErrorCode.READ_INTERRUPTED),
                reading_started_at=None,
            )
            .execution_options(synchronize_session=False)
        ).rowcount
        db.commit()
        return int(queued or 0) + int(interrupted or 0)
    except Exception as exc:
        db.rollback()
        logger.warning("startup recovery skipped: %s", type(exc).__name__)
        return 0
    finally:
        db.close()
