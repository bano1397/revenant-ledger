"""The read pipeline: image bytes + schema + reader -> ReadResult of proposed rows.

No database or file writes happen here. Every row is returned as ``proposed``.
"""

from __future__ import annotations

from ghost_reader.arithmetic import check_total
from ghost_reader.boxes import box_2d_to_bbox, sanitise_bbox
from ghost_reader.cells import normalise_cell
from ghost_reader.errors import ReadError
from ghost_reader.images import prepare_image
from ghost_reader.models import BBox, ProposedRow, ReadResult
from ghost_reader.readers.base import PageReader, RawRow
from ghost_reader.schema import RegisterSchema

MAX_ROWS = 200
MAX_WARNINGS = 50
MAX_WARNING_CHARS = 300
MAX_MODEL_CHARS = 100
LOCATION_UNKNOWN = "line location unknown"
NO_ROWS = "no rows were found"


def _locate(row: RawRow) -> tuple[BBox, bool]:
    if row.box_2d is not None:
        # A malformed box_2d never falls back to bbox.
        return sanitise_bbox(box_2d_to_bbox(row.box_2d))
    return sanitise_bbox(row.bbox)


def _build_row(raw: RawRow, schema: RegisterSchema, year: int | None) -> ProposedRow:
    cells = {col.name: normalise_cell(raw.cells.get(col.name), col, year) for col in schema.columns}
    bbox, known = _locate(raw)
    warnings = [] if known else [LOCATION_UNKNOWN]
    # raw.status is deliberately discarded.
    return ProposedRow(line_number=1, cells=cells, bbox=bbox, status="proposed", warnings=warnings)


def _cap_warnings(warnings: list[str]) -> list[str]:
    cleaned = [w[:MAX_WARNING_CHARS] for w in warnings if w]
    if len(cleaned) <= MAX_WARNINGS:
        return cleaned
    kept = cleaned[: MAX_WARNINGS - 1]
    omitted = len(cleaned) - len(kept)
    return [*kept, f"{omitted} more warnings omitted"]


def _clean_model(reader: object) -> str | None:
    model = getattr(reader, "model", None)
    if not isinstance(model, str) or not model.strip():
        return None
    model = model.strip()
    return model if len(model) <= MAX_MODEL_CHARS else None


def read_page(
    image: bytes,
    schema: RegisterSchema,
    reader: PageReader,
    year: int | None = None,
) -> ReadResult:
    """Read one page. Errors from image checks or the reader propagate unchanged."""
    prepared = prepare_image(image)
    raw_page = reader.read(prepared, schema)

    if len(raw_page.rows) > MAX_ROWS:
        raise ReadError(
            f"reader returned {len(raw_page.rows)} rows; the limit is {MAX_ROWS}",
            kind="too_many_rows",
        )

    built = [_build_row(raw, schema, year) for raw in raw_page.rows]
    built.sort(key=lambda r: r.bbox.y_min)  # stable: reader order breaks ties
    rows = [r.model_copy(update={"line_number": i}) for i, r in enumerate(built, start=1)]

    flag, warnings = check_total(rows, schema, raw_page.written_total)
    warnings = list(warnings)
    if not rows:
        warnings.append(NO_ROWS)

    return ReadResult(
        schema_name=schema.name,
        rows=rows,
        arithmetic=flag,
        warnings=_cap_warnings(warnings),
        model=_clean_model(reader),
    )
