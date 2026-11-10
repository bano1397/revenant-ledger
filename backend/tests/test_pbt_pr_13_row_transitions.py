"""PBT-PR-13 / Property 9: row status follows the three allowed transitions.

For any sequence of edit, confirm, reject, restore, link and create-new actions
only ``proposed->confirmed``, ``proposed->rejected`` and ``rejected->proposed``
change a row's status. Every other action returns 409 with the specified code
and changes nothing. After every action a read Page is ``reviewed`` exactly
when no row is ``proposed``.

**Validates: Requirements 3.16, 3.23, 3.24, 3.25, 3.26, 4.23**
"""
from __future__ import annotations

import uuid
from typing import Any

from fastapi.testclient import TestClient
from hypothesis import HealthCheck, given, settings, strategies as st
from sqlalchemy import func, select

from app import dependencies as deps
from app.main import app
from app.models.audit import AuditRecord
from app.models.customer import Customer
from app.models.entry import Entry
from app.models.page import Page
from app.models.page_row import PageRow
from app.services.corrections_logger import CorrectionsLogger
from app.services.image_store import LocalImageStore, image_key
from tests.helpers import make_env, make_settings, png_bytes

ACTIONS = ("edit", "confirm", "reject", "restore", "link", "create_new")
ROW_COUNT = 2
IMAGE = png_bytes(64, 64, seed=5)

# status -> {action: (expected http status, expected next status)} for the failing cases
_BLOCKED = {"confirmed": "ROW_ALREADY_CONFIRMED", "rejected": "ROW_ALREADY_REJECTED"}


def _expected(action: str, status: str) -> tuple[int, str, str | None]:
    """(http status, next row status, error code) for ``action`` on a row in ``status``."""
    if action == "restore":
        if status == "rejected":
            return 200, "proposed", None
        return 409, status, "ROW_NOT_REJECTED"
    if status != "proposed":
        return 409, status, _BLOCKED[status]
    if action == "confirm":
        return 200, "confirmed", None
    if action == "reject":
        return 200, "rejected", None
    return (201 if action == "create_new" else 200), "proposed", None


def _seed(env, store: LocalImageStore) -> tuple[str, list[str], str]:
    page_id = str(uuid.uuid4())
    key = image_key(page_id, "png")
    customer = Customer(name="Ali")
    env.session.add(customer)
    env.session.add(
        Page(
            id=page_id,
            status="ready_for_review",
            page_number=1,
            year=2024,
            image_key=key,
            image_format="png",
            image_sha256="0" * 64,
            model_used="primary-test-model",
            models_tried=["primary-test-model"],
            warnings=[],
        )
    )
    env.session.flush()
    row_ids = []
    for line in range(1, ROW_COUNT + 1):
        row = PageRow(
            page_id=page_id,
            line_number=line,
            status="proposed",
            bbox_x_min=0.1,
            bbox_y_min=0.1 * line,
            bbox_x_max=0.9,
            bbox_y_max=0.1 * line + 0.05,
            warnings=[],
            customer_id=customer.id,
            link_status="shopkeeper",
            date_ai="2024-10-01",
            date_current="2024-10-01",
            date_confidence="high",
            date_unclear=False,
            customer_ai="Ali",
            customer_current="Ali",
            customer_confidence="high",
            customer_unclear=False,
            item_ai="Rice",
            item_current="Rice",
            item_confidence="high",
            item_unclear=False,
            amount_paisa_ai=1000 * line,
            amount_paisa_current=1000 * line,
            amount_paisa_confidence="high",
            amount_paisa_unclear=False,
            type_ai="udhaar",
            type_current="udhaar",
            type_confidence="high",
            type_unclear=False,
        )
        env.session.add(row)
        env.session.flush()
        row_ids.append(row.id)
    env.session.commit()
    store.save(key, IMAGE)
    return page_id, row_ids, customer.id


def _statuses(env, row_ids: list[str]) -> list[str]:
    env.session.expire_all()
    return [env.session.get(PageRow, rid).status for rid in row_ids]


def _snapshot(env) -> tuple[Any, ...]:
    env.session.expire_all()
    rows = env.session.scalars(select(PageRow).order_by(PageRow.id)).all()
    row_state = [
        tuple(getattr(r, c.name) for c in PageRow.__table__.columns) for r in rows
    ]
    return (
        row_state,
        env.session.scalar(select(func.count()).select_from(AuditRecord)),
        env.session.scalar(select(func.count()).select_from(Entry)),
        env.session.scalar(select(func.count()).select_from(Customer)),
    )


def _call(client: TestClient, page_id: str, row_id: str, action: str, customer_id: str, n: int):
    base = f"/pages/{page_id}/rows/{row_id}"
    if action == "edit":
        return client.patch(base, json={"item": f"Item {n}"})
    if action == "link":
        return client.post(f"{base}/customer", json={"action": "link", "customer_id": customer_id})
    if action == "create_new":
        return client.post(f"{base}/customer", json={"action": "create_new", "name": f"New {n}"})
    return client.post(f"{base}/{action}")


@settings(
    max_examples=40,
    deadline=None,
    suppress_health_check=[HealthCheck.too_slow, HealthCheck.data_too_large],
)
@given(
    steps=st.lists(
        st.tuples(st.integers(0, ROW_COUNT - 1), st.sampled_from(ACTIONS)),
        min_size=1,
        max_size=14,
    )
)
def test_row_status_follows_allowed_transitions(tmp_path_factory, steps):
    base = tmp_path_factory.mktemp("row_transitions")
    with make_env() as env:
        store = LocalImageStore(base / "page_images")
        page_id, row_ids, customer_id = _seed(env, store)
        cfg = make_settings(base)
        logger = CorrectionsLogger(cfg.corrections_dir)
        overrides = {
            deps.get_image_store: lambda: store,
            deps.get_corrections_logger: lambda: logger,
        }
        app.dependency_overrides.update(overrides)
        try:
            client = TestClient(app)
            model = ["proposed"] * ROW_COUNT
            for n, (index, action) in enumerate(steps):
                expected_http, expected_next, expected_code = _expected(action, model[index])
                before = _snapshot(env)

                response = _call(client, page_id, row_ids[index], action, customer_id, n)

                assert response.status_code == expected_http, (action, model, response.text)
                if expected_code is not None:
                    assert response.json()["error_code"] == expected_code
                    assert _snapshot(env) == before  # a refused action changes nothing
                model[index] = expected_next

                # only the targeted row's status may change, and only as modelled
                assert _statuses(env, row_ids) == model

                page = client.get(f"/pages/{page_id}")
                assert page.status_code == 200, page.text
                expected_page = "ready_for_review" if "proposed" in model else "reviewed"
                assert page.json()["status"] == expected_page
        finally:
            for dependency in overrides:
                app.dependency_overrides.pop(dependency, None)
