"""PBT-PR-12.12: invalid uploads leave no trace; valid uploads use only generated names.

# Feature: page-review, Property 17: Invalid uploads leave no trace and valid uploads use
# only generated names
"""
from __future__ import annotations

import re

import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st
from sqlalchemy import func, select

from app.models.page import Page
from app.routers import pages as pages_router
from tests.helpers import PRIMARY_TEST_MODEL, png_bytes, raw_page, raw_row

_SETTINGS = settings(suppress_health_check=[HealthCheck.function_scoped_fixture])
_KEY = re.compile(
    r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\.(jpg|png|webp)$"
)
_MAGIC = (b"\xff\xd8", b"\x89PNG", b"RIFF")
_GOOD_IMAGE = png_bytes(seed=11)


def _page_count(app_client) -> int:
    return app_client.db.scalar(select(func.count()).select_from(Page)) or 0


def _stored(app_client) -> list[str]:
    root = app_client.store._root
    return sorted(p.name for p in root.iterdir()) if root.exists() else []


def _post(app_client, data: bytes, filename: str = "page.png", **form):
    files = {"file": (filename, data, "application/octet-stream")}
    return app_client.post("/pages", files=files, data=form)


def _assert_no_trace(app_client, before_pages: int, before_files: list[str]) -> None:
    assert _page_count(app_client) == before_pages
    assert _stored(app_client) == before_files
    assert app_client.factory.calls == []


def _is_valid_year(text: str) -> bool:
    return bool(re.fullmatch(r"[0-9]+", text.strip())) and 1900 <= int(text.strip()) <= 2100


def _is_valid_number(text: str) -> bool:
    return bool(re.fullmatch(r"[0-9]+", text.strip())) and int(text.strip()) >= 1


_FORM_TEXT = st.text(
    alphabet=st.characters(
        blacklist_categories=("Cs", "Cc"), blacklist_characters="\x00\r\n"
    ),
    min_size=1,
    max_size=12,
).filter(lambda s: s.strip() != "")


@_SETTINGS
@given(
    data=st.binary(min_size=1, max_size=300).filter(lambda b: not b.startswith(_MAGIC)),
    name=st.text(min_size=1, max_size=20).filter(lambda s: "\x00" not in s),
)
def test_non_image_bytes_leave_no_trace(app_client, data: bytes, name: str) -> None:
    """**Validates: Requirements 1.3, 1.6**"""
    pages, files = _page_count(app_client), _stored(app_client)
    resp = _post(app_client, data, filename=name)
    assert resp.status_code == 422, resp.text
    assert resp.json()["error_code"] in {"IMAGE_UNSUPPORTED_FORMAT", "IMAGE_UNDECODABLE"}
    _assert_no_trace(app_client, pages, files)


@_SETTINGS
@given(year=_FORM_TEXT.filter(lambda s: not _is_valid_year(s)))
def test_bad_year_leaves_no_trace(app_client, year: str) -> None:
    """**Validates: Requirements 1.8**"""
    pages, files = _page_count(app_client), _stored(app_client)
    resp = _post(app_client, _GOOD_IMAGE, year=year)
    assert resp.status_code == 422, resp.text
    assert resp.json()["error_code"] == "INVALID_YEAR"
    _assert_no_trace(app_client, pages, files)


@_SETTINGS
@given(number=_FORM_TEXT.filter(lambda s: not _is_valid_number(s)))
def test_bad_page_number_leaves_no_trace(app_client, number: str) -> None:
    """**Validates: Requirements 1.10**"""
    pages, files = _page_count(app_client), _stored(app_client)
    resp = _post(app_client, _GOOD_IMAGE, page_number=number)
    assert resp.status_code == 422, resp.text
    assert resp.json()["error_code"] == "INVALID_PAGE_NUMBER"
    _assert_no_trace(app_client, pages, files)


@_SETTINGS
@given(limit=st.integers(min_value=50, max_value=400), seed=st.integers(0, 10_000))
def test_oversize_image_leaves_no_trace(app_client, limit: int, seed: int) -> None:
    """**Validates: Requirements 1.6**"""
    data = png_bytes(width=200, height=200, seed=seed)
    assert len(data) > limit
    pages, files = _page_count(app_client), _stored(app_client)
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(pages_router, "MAX_IMAGE_BYTES", limit)
        resp = _post(app_client, data)
    assert resp.status_code == 413, resp.text
    assert resp.json()["error_code"] == "IMAGE_TOO_LARGE"
    _assert_no_trace(app_client, pages, files)


def test_empty_file_leaves_no_trace(app_client) -> None:
    """**Validates: Requirements 1.6**"""
    resp = _post(app_client, b"")
    assert resp.status_code == 422
    assert resp.json()["error_code"] == "IMAGE_EMPTY"
    _assert_no_trace(app_client, 0, [])


@_SETTINGS
@given(
    name=st.one_of(
        st.text(min_size=1, max_size=30).filter(lambda s: "\x00" not in s),
        st.sampled_from(
            ["../../etc/passwd.png", "..\\evil.jpg", "/abs/path.webp", "ledger صفحہ.png"]
        ),
    ),
    seed=st.integers(0, 1_000_000),
)
def test_valid_upload_uses_only_generated_names(app_client, name: str, seed: int) -> None:
    """**Validates: Requirements 2.1**"""
    app_client.factory._remaining.setdefault(PRIMARY_TEST_MODEL, []).append(
        raw_page([raw_row()])
    )
    before = set(_stored(app_client))
    resp = _post(app_client, png_bytes(seed=seed), filename=name, allow_duplicate="true")
    assert resp.status_code == 201, resp.text

    new_files = set(_stored(app_client)) - before
    assert len(new_files) == 1
    (stored,) = new_files
    assert _KEY.match(stored)
    page = app_client.db.get(Page, resp.json()["page_id"])
    assert page.image_key == stored
    assert stored.startswith(page.id)
    # The client file name is not part of the stored key or any path under the store.
    stem = name.rsplit(".", 1)[0]
    if len(stem) >= 3:
        assert stem not in stored
    for path in app_client.store._root.rglob("*"):
        assert path.parent == app_client.store._root
