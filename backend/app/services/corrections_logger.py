"""Corrections_Logger: one JSON record plus one PNG crop per edited AI value.

Rules (Requirement 7):
- the PNG is published first and the JSON last, so a JSON never points at a
  missing PNG;
- both files share one UUID base name and nothing is ever overwritten;
- each file is written to a temp file inside the directory and published with
  ``os.link`` (fails if the name exists) then the temp is removed;
- the record holds no keys, environment values or image bytes;
- failures are reported as a ``CORRECTION_LOG_FAILED`` notice, never raised
  by :meth:`CorrectionsLogger.log_correction`.
"""

from __future__ import annotations

import json
import logging
import os
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from app.services.cropping import render_crop
from app.services.messages import ErrorCode, notice

logger = logging.getLogger(__name__)

MAX_ID_TRIES = 5
_BBOX_KEYS = ("x_min", "y_min", "x_max", "y_max")


class CorrectionLogError(Exception):
    """A correction could not be written. The message never contains field values."""


@dataclass(frozen=True)
class CorrectionInput:
    page_id: str
    page_number: int | None
    row_id: str
    line_number: int
    field: str
    ai_value: str | int | None
    corrected_value: str | int
    previous_value: str | int | None
    bbox: dict[str, float]
    crop_url: str
    model_used: str | None


@dataclass(frozen=True)
class LogOutcome:
    """``correction_id`` is set on success; ``notice`` is set on failure."""

    correction_id: str | None
    notice: dict[str, str] | None


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _timestamp(moment: datetime) -> str:
    if moment.tzinfo is not None:
        moment = moment.astimezone(timezone.utc)
    return moment.strftime("%Y-%m-%dT%H:%M:%SZ")


class CorrectionsLogger:
    def __init__(
        self,
        directory: Path,
        uuid_factory: Callable[[], Any] = uuid.uuid4,
        clock: Callable[[], datetime] = _utcnow,
    ) -> None:
        self._directory = Path(directory)
        self._uuid_factory = uuid_factory
        self._clock = clock

    # ------------------------------------------------------------------ public

    def log_correction(
        self, data: CorrectionInput, image_bytes: bytes | None
    ) -> LogOutcome:
        """Render the crop, write PNG then JSON. Never raises.

        ``image_bytes`` is the Page_Image (``None`` when missing). If the crop
        cannot be produced, no file is written.
        """
        try:
            if image_bytes is None:
                raise CorrectionLogError("page image missing")
            crop_png = self._render(data, image_bytes)
            correction_id = self.write(data, crop_png)
        except Exception as exc:  # noqa: BLE001 - the edit must never fail on logging
            # Type only: no field values, no paths, no image data.
            logger.warning("correction log failed: %s", type(exc).__name__)
            return LogOutcome(None, notice(ErrorCode.CORRECTION_LOG_FAILED))
        return LogOutcome(correction_id, None)

    def write(self, data: CorrectionInput, crop_png: bytes) -> str:
        """Write ``<id>.png`` then ``<id>.json``. Returns the correction id.

        Raises CorrectionLogError on any failure; leaves no PNG without its JSON.
        """
        try:
            self._directory.mkdir(parents=True, exist_ok=True)
            root = self._directory.resolve()
        except OSError as exc:
            raise CorrectionLogError("directory unavailable") from exc

        for _ in range(MAX_ID_TRIES):
            correction_id = str(self._uuid_factory())
            png_path = root / f"{correction_id}.png"
            json_path = root / f"{correction_id}.json"
            self._check_inside(root, png_path)
            self._check_inside(root, json_path)
            if os.path.lexists(png_path) or os.path.lexists(json_path):
                continue
            try:
                self._publish(root, png_path, crop_png)
            except FileExistsError:
                continue
            except OSError as exc:
                raise CorrectionLogError("png write failed") from exc

            record = self._record(data, correction_id)
            payload = json.dumps(record, ensure_ascii=False, indent=2).encode("utf-8")
            try:
                self._publish(root, json_path, payload)
            except FileExistsError:
                self._remove(png_path)
                continue
            except Exception as exc:  # noqa: BLE001
                self._remove(png_path)
                raise CorrectionLogError("json write failed") from exc
            return correction_id
        raise CorrectionLogError("no free correction id")

    # ----------------------------------------------------------------- helpers

    @staticmethod
    def _render(data: CorrectionInput, image_bytes: bytes) -> bytes:
        bbox = tuple(data.bbox.get(k) for k in _BBOX_KEYS)
        return render_crop(image_bytes, bbox).png

    def _record(self, data: CorrectionInput, correction_id: str) -> dict[str, Any]:
        return {
            "correction_id": correction_id,
            "page": {"page_id": data.page_id, "page_number": data.page_number},
            "row": {"row_id": data.row_id, "line_number": data.line_number},
            "field": data.field,
            "ai_value": data.ai_value,
            "corrected_value": data.corrected_value,
            "previous_value": data.previous_value,
            "bbox": dict(data.bbox),
            "crop_file": f"{correction_id}.png",
            "crop_url": data.crop_url,
            "model_used": data.model_used,
            "corrected_at": _timestamp(self._clock()),
        }

    @staticmethod
    def _check_inside(root: Path, target: Path) -> None:
        if target.resolve().parent != root:
            raise CorrectionLogError("target outside corrections directory")

    @staticmethod
    def _remove(path: Path) -> None:
        try:
            path.unlink()
        except OSError:
            pass

    @staticmethod
    def _publish(root: Path, final: Path, content: bytes) -> None:
        """Atomically create ``final`` with ``content``; never overwrite.

        Raises FileExistsError when ``final`` already exists.
        """
        tmp = root / f".tmp-{uuid.uuid4().hex}.part"
        try:
            with open(tmp, "wb") as fh:
                fh.write(content)
                fh.flush()
                os.fsync(fh.fileno())
            try:
                os.link(tmp, final)
            except FileExistsError:
                raise
            except (OSError, NotImplementedError):
                # Filesystem refuses hard links: replace after an existence check.
                if os.path.lexists(final):
                    raise FileExistsError(final.name) from None
                os.replace(tmp, final)
        finally:
            try:
                tmp.unlink()
            except FileNotFoundError:
                pass
            except OSError:
                pass
