"""PBT-PR-18: correction files are a consistent, collision-safe, contained pair.

**Validates: Requirements 7.6, 7.7, 7.8, 7.19, 7.21, 7.22**
"""

from __future__ import annotations

import io
import json
import uuid
from pathlib import Path

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st
from PIL import Image

from app.services.corrections_logger import (
    CorrectionInput,
    CorrectionLogError,
    CorrectionsLogger,
)

ID_POOL = [str(uuid.UUID(int=i)) for i in range(1, 4)]  # small pool forces collisions


def _png(width: int = 3, height: int = 2) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (width, height), (10, 20, 30)).save(buf, format="PNG")
    return buf.getvalue()


def _data() -> CorrectionInput:
    return CorrectionInput(
        page_id="p1",
        page_number=1,
        row_id="r1",
        line_number=1,
        field="amount_paisa",
        ai_value=100,
        corrected_value=200,
        previous_value=None,
        bbox={"x_min": 0.0, "y_min": 0.0, "x_max": 1.0, "y_max": 1.0},
        crop_url="/pages/p1/rows/r1/crop",
        model_used=None,
    )


operation = st.fixed_dictionaries(
    {
        "ids": st.lists(st.sampled_from(ID_POOL), min_size=0, max_size=4),
        "fail": st.sampled_from(["none", "none", "png", "json", "render"]),
    }
)


def _snapshot(directory: Path) -> dict[str, bytes]:
    return {p.name: p.read_bytes() for p in directory.iterdir() if p.is_file()}


def _install_failure(logger: CorrectionsLogger, fail: str) -> None:
    real = CorrectionsLogger._publish

    def faulty(root: Path, final: Path, content: bytes) -> None:
        if fail == "png" and final.suffix == ".png":
            raise OSError("injected png failure")
        if fail == "json" and final.suffix == ".json":
            raise OSError("injected json failure")
        real(root, final, content)

    logger._publish = faulty  # type: ignore[method-assign]


@settings(max_examples=40, deadline=None)
@given(ops=st.lists(operation, min_size=1, max_size=8))
def test_correction_files_are_consistent_pair(
    ops: list[dict], tmp_path_factory: pytest.TempPathFactory
) -> None:
    directory = tmp_path_factory.mktemp("corrections")
    for op in ops:
        ids = iter(op["ids"])
        logger = CorrectionsLogger(
            directory, uuid_factory=lambda ids=ids: next(ids, None) or uuid.uuid4()
        )
        _install_failure(logger, op["fail"])
        before = _snapshot(directory)

        if op["fail"] == "render":
            outcome = logger.log_correction(_data(), b"not an image")
            assert outcome.correction_id is None and outcome.notice is not None
            assert _snapshot(directory) == before  # failed PNG production: no JSON
            continue

        try:
            correction_id = logger.write(_data(), _png())
        except CorrectionLogError:
            correction_id = None
        after = _snapshot(directory)

        # nothing existing is overwritten or removed
        for name, content in before.items():
            assert after[name] == content
        # no temporary file remains
        assert not [n for n in after if n.startswith(".tmp-") or n.endswith(".part")]

        new = set(after) - set(before)
        if correction_id is None:
            assert new == set()  # failed PNG leaves no JSON; failed JSON leaves no PNG
        if op["fail"] in ("png", "json"):
            assert correction_id is None
        if op["fail"] == "none":
            assert correction_id is not None
            assert new == {f"{correction_id}.png", f"{correction_id}.json"}

    # global invariants over every file produced
    root = directory.resolve()
    files = _snapshot(directory)
    jsons = [n for n in files if n.endswith(".json")]
    pngs = [n for n in files if n.endswith(".png")]
    assert len(jsons) == len(pngs)
    for name in jsons:
        base = name[: -len(".json")]
        record = json.loads(files[name])
        crop_file = record["crop_file"]
        assert crop_file == f"{base}.png"
        assert not crop_file.startswith("/") and ".." not in crop_file
        resolved = (directory / crop_file).resolve()
        assert resolved.parent == root and resolved.is_file()
        with Image.open(io.BytesIO(files[crop_file])) as img:
            assert img.format == "PNG"
            img.load()
