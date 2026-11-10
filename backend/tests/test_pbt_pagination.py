"""Property 26: list endpoints return exact slices and reject bad paging (pages half).

**Validates: Requirements 1.26, 9.11, 9.12**
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient
from hypothesis import HealthCheck, given, settings, strategies as st

from app.main import app
from app.models.page import Page
from tests.helpers.env import make_env

STATUSES = ["queued", "reading", "pending_read", "ready_for_review", "reviewed"]
BASE = datetime(2024, 1, 1, tzinfo=timezone.utc)
_SETTINGS = settings(max_examples=40, deadline=None, suppress_health_check=[HealthCheck.too_slow])


def _seed(env, statuses: list[str]) -> None:
    for i, status in enumerate(statuses):
        env.session.add(
            Page(
                id=f"p{i:03d}",
                status=status,
                image_key=f"p{i:03d}.jpg",
                image_format="jpeg",
                image_sha256="0" * 64,
                created_at=BASE + timedelta(minutes=i),
            )
        )
    env.session.commit()


def _expected_ids(statuses: list[str], status: str | None) -> list[str]:
    ids = [f"p{i:03d}" for i, s in enumerate(statuses) if status in (None, s)]
    return list(reversed(ids))  # newest first


@_SETTINGS
@given(
    statuses=st.lists(st.sampled_from(STATUSES), max_size=30),
    limit=st.integers(1, 200),
    offset=st.integers(0, 40),
    status=st.one_of(st.none(), st.sampled_from(STATUSES)),
)
def test_pages_slice_total_and_echo(statuses, limit, offset, status):
    with make_env() as env:
        _seed(env, statuses)
        params: dict[str, str] = {"limit": str(limit), "offset": str(offset)}
        if status:
            params["status"] = status
        body = TestClient(app).get("/pages", params=params).json()
        expected = _expected_ids(statuses, status)
        assert [p["page_id"] for p in body["items"]] == expected[offset : offset + limit]
        assert body["total"] == len(expected)
        assert body["limit"] == limit and body["offset"] == offset


@_SETTINGS
@given(
    statuses=st.lists(st.sampled_from(STATUSES), max_size=30),
    limit=st.integers(1, 10),
    status=st.one_of(st.none(), st.sampled_from(STATUSES)),
)
def test_pages_walking_offsets_concatenates_to_whole_list(statuses, limit, status):
    with make_env() as env:
        _seed(env, statuses)
        client = TestClient(app)
        expected = _expected_ids(statuses, status)
        seen: list[str] = []
        offset = 0
        while True:
            params = {"limit": str(limit), "offset": str(offset)}
            if status:
                params["status"] = status
            body = client.get("/pages", params=params).json()
            seen.extend(p["page_id"] for p in body["items"])
            offset += limit
            if offset >= body["total"]:
                break
        assert seen == expected


_BAD = st.one_of(
    st.sampled_from(["0", "-1", "201", "1.5", "abc", "", " ", "1e2", "+5"]),
    st.integers(max_value=0, min_value=-10_000).map(str),
    st.integers(min_value=201, max_value=10**6).map(str),
)


@_SETTINGS
@given(bad=_BAD, which=st.sampled_from(["limit", "offset"]))
def test_pages_bad_paging_is_422(bad, which):
    # offset has no upper bound and 0 is valid for it, so only reject what is invalid there.
    if which == "offset" and bad.isdigit():
        return
    with make_env():
        resp = TestClient(app).get("/pages", params={which: bad})
        assert resp.status_code == 422
        assert resp.json()["error_code"] == "INVALID_PAGINATION"
