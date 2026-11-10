"""Property 26: list endpoints return exact slices and reject bad paging (rows half).

The pages half lives in ``test_pbt_pagination.py``.

**Validates: Requirements 3.1, 9.11, 9.12**
"""
from __future__ import annotations

from datetime import datetime, timezone

from fastapi.testclient import TestClient
from hypothesis import HealthCheck, given, settings, strategies as st

from app.main import app
from app.models.page import Page
from app.models.page_row import PageRow
from tests.helpers.env import make_env

ROW_STATUSES = ["proposed", "confirmed", "rejected"]
_SETTINGS = settings(max_examples=40, deadline=None, suppress_health_check=[HealthCheck.too_slow])
PAGE_ID = "page-under-test"


def _seed(env, statuses: list[str], order: list[int]) -> None:
    """Insert a Page and one row per status; ``order`` is the insertion order."""
    env.session.add(
        Page(
            id=PAGE_ID,
            status="ready_for_review",
            image_key="p.jpg",
            image_format="jpeg",
            image_sha256="0" * 64,
            created_at=datetime(2024, 1, 1, tzinfo=timezone.utc),
        )
    )
    env.session.add(
        Page(
            id="other-page",
            status="ready_for_review",
            image_key="o.jpg",
            image_format="jpeg",
            image_sha256="1" * 64,
            created_at=datetime(2024, 1, 2, tzinfo=timezone.utc),
        )
    )
    env.session.commit()

    def make(page_id: str, idx: int, status: str) -> PageRow:
        kw: dict = {}
        for f in ("date", "customer", "item", "amount_paisa", "type"):
            kw[f"{f}_confidence"] = "high"
            kw[f"{f}_unclear"] = False
        return PageRow(
            id=f"{page_id}-r{idx:03d}",
            page_id=page_id,
            line_number=idx + 1,
            status=status,
            bbox_x_min=0.0,
            bbox_y_min=0.0,
            bbox_x_max=1.0,
            bbox_y_max=1.0,
            warnings=[],
            **kw,
        )

    for idx in order:
        env.session.add(make(PAGE_ID, idx, statuses[idx]))
    # A row on another page must never leak into the listing.
    env.session.add(make("other-page", 0, "proposed"))
    env.session.commit()


def _expected_ids(statuses: list[str], status: str | None) -> list[str]:
    return [
        f"{PAGE_ID}-r{i:03d}" for i, s in enumerate(statuses) if status in (None, s)
    ]


@st.composite
def _rows(draw):
    statuses = draw(st.lists(st.sampled_from(ROW_STATUSES), max_size=30))
    order = draw(st.permutations(list(range(len(statuses)))))
    return statuses, order


@_SETTINGS
@given(
    data=_rows(),
    limit=st.integers(1, 200),
    offset=st.integers(0, 40),
    status=st.one_of(st.none(), st.sampled_from(ROW_STATUSES)),
)
def test_rows_slice_total_and_echo(data, limit, offset, status):
    statuses, order = data
    with make_env() as env:
        _seed(env, statuses, order)
        params: dict[str, str] = {"limit": str(limit), "offset": str(offset)}
        if status:
            params["status"] = status
        resp = TestClient(app).get(f"/pages/{PAGE_ID}/rows", params=params)
        assert resp.status_code == 200
        body = resp.json()
        expected = _expected_ids(statuses, status)
        assert [r["row_id"] for r in body["items"]] == expected[offset : offset + limit]
        lines = [r["line_number"] for r in body["items"]]
        assert lines == sorted(lines)
        assert body["total"] == len(expected)
        assert body["limit"] == limit and body["offset"] == offset


@_SETTINGS
@given(
    data=_rows(),
    limit=st.integers(1, 10),
    status=st.one_of(st.none(), st.sampled_from(ROW_STATUSES)),
)
def test_rows_walking_offsets_concatenates_to_whole_list(data, limit, status):
    statuses, order = data
    with make_env() as env:
        _seed(env, statuses, order)
        client = TestClient(app)
        expected = _expected_ids(statuses, status)
        seen: list[str] = []
        offset = 0
        while True:
            params = {"limit": str(limit), "offset": str(offset)}
            if status:
                params["status"] = status
            body = client.get(f"/pages/{PAGE_ID}/rows", params=params).json()
            seen.extend(r["row_id"] for r in body["items"])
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
def test_rows_bad_paging_is_422(bad, which):
    # offset has no upper bound and 0 is valid for it, so only reject what is invalid there.
    if which == "offset" and bad.isdigit():
        return
    with make_env() as env:
        _seed(env, ["proposed", "confirmed"], [0, 1])
        resp = TestClient(app).get(f"/pages/{PAGE_ID}/rows", params={which: bad})
        assert resp.status_code == 422
        assert resp.json()["error_code"] == "INVALID_PAGINATION"


@_SETTINGS
@given(page_id=st.text(alphabet="abcdef0123456789-", min_size=1, max_size=20))
def test_rows_unknown_page_is_404(page_id):
    with make_env() as env:
        _seed(env, ["proposed"], [0])
        if page_id in (PAGE_ID, "other-page"):
            return
        resp = TestClient(app).get(f"/pages/{page_id}/rows")
        assert resp.status_code == 404
        assert resp.json()["error_code"] == "PAGE_NOT_FOUND"
