"""Property 3: alias saving follows the Name_Key rule.

For any Customer with Aliases, any written text and any ``save_alias`` flag, the
customer action answers ``alias_saved`` true, and an Alias for the written text
exists, exactly when ``save_alias`` is true and the Name_Key of the text differs
from the Name_Key of the name and of every existing Alias. With ``save_alias``
false no Alias is created.

**Validates: Requirements 4.18, 4.19, 4.20**
"""
from __future__ import annotations

import uuid

from fastapi.testclient import TestClient
from hypothesis import HealthCheck, given, settings, strategies as st
from sqlalchemy import select

from app.main import app
from app.models.audit import AuditRecord
from app.models.customer import Customer, CustomerAlias
from app.models.page import Page
from app.models.page_row import PageRow
from app.services.name_matcher import name_key
from tests.helpers import make_env

# --- generators -------------------------------------------------------------------------

# Spelling variants share a Name_Key (case, spacing, Urdu/Latin forms are left to name_key).
names = st.sampled_from(
    ["Ali", "علی", "Sara Bibi", "Chaudhry Store", "Muhammad Ahmed", "Bilal"]
)
alias_texts = st.sampled_from(
    ["Ali bhai", "ALI", "  ali  ", "علی بھائی", "Sara", "sara   bibi", "Chaudhry", "Bilal Sb"]
)
written_texts = st.one_of(
    st.none(),
    st.sampled_from(
        [
            "", "   ", "Ali", "ali", "  ALI ", "Ali bhai", "ALI BHAI", "علی", "علی بھائی",
            "Sara", "Sara Bibi", "sara bibi", "Chaudhry Store", "Ahmed", "Bilal Sb", "Zain",
            "Ali Raza", "خالد",
        ]
    ),
    st.text(alphabet="AaBbLlIi سعلی.-", min_size=0, max_size=10),
)


@st.composite
def scenarios(draw):
    name = draw(names)
    aliases = draw(st.lists(alias_texts, max_size=4, unique=True))
    return name, aliases, draw(written_texts), draw(st.booleans()), draw(st.booleans())


# --- harness ----------------------------------------------------------------------------


def _seed(db, name: str, aliases: list[str], written: str | None) -> tuple[Customer, str, str]:
    customer = Customer(name=name)
    db.add(customer)
    db.flush()
    for alias in aliases:
        db.add(CustomerAlias(customer_id=customer.id, alias=alias))
    page = Page(
        status="ready_for_review", image_key=f"{uuid.uuid4().hex}.png",
        image_format="png", image_sha256="0" * 64,
    )
    db.add(page)
    db.flush()
    row = PageRow(
        page_id=page.id, line_number=1, status="proposed",
        date_confidence="high", date_unclear=False,
        customer_ai=written, customer_current=written,
        customer_confidence="high", customer_unclear=written is None,
        item_confidence="high", item_unclear=False,
        amount_paisa_confidence="high", amount_paisa_unclear=False,
        type_confidence="high", type_unclear=False,
        bbox_x_min=0.0, bbox_y_min=0.0, bbox_x_max=1.0, bbox_y_max=1.0,
    )
    db.add(row)
    db.commit()
    return customer, page.id, row.id


def _expected_alias_saved(name: str, aliases: list[str], written: str | None, save: bool) -> bool:
    text = (written or "").strip()
    if not save or not text:
        return False
    known = {name_key(name), *(name_key(a) for a in aliases)}
    return name_key(text) not in known


def _alias_texts(db, customer_id: str) -> list[str]:
    return sorted(
        db.scalars(
            select(CustomerAlias.alias).where(CustomerAlias.customer_id == customer_id)
        ).all()
    )


# --- the property -----------------------------------------------------------------------


@settings(
    max_examples=60,
    deadline=None,
    suppress_health_check=[HealthCheck.too_slow, HealthCheck.data_too_large],
)
@given(scenario=scenarios())
def test_alias_saved_exactly_when_name_key_is_new(scenario):
    name, aliases, written, save_alias, create_new = scenario
    with make_env() as env:
        db = env.session
        customer, page_id, row_id = _seed(db, name, aliases, written)
        before = _alias_texts(db, customer.id)
        client = TestClient(app)
        if create_new:
            body = {"action": "create_new", "name": name, "save_alias": save_alias}
            known_aliases: list[str] = []  # a brand-new Customer has no Aliases
            response = client.post(f"/pages/{page_id}/rows/{row_id}/customer", json=body)
            assert response.status_code == 201, response.text
            target_id = response.json()["customer_id"]
            assert target_id != customer.id
            before = []
        else:
            body = {"action": "link", "customer_id": customer.id, "save_alias": save_alias}
            known_aliases = aliases
            response = client.post(f"/pages/{page_id}/rows/{row_id}/customer", json=body)
            assert response.status_code == 200, response.text
            target_id = customer.id

        data = response.json()
        expected = _expected_alias_saved(name, known_aliases, written, save_alias)
        assert data["alias_saved"] is expected
        db.expire_all()
        after = _alias_texts(db, target_id)
        if expected:
            assert after == sorted([*before, (written or "").strip()])
        else:
            assert after == before  # nothing created
        if not save_alias:
            assert after == before
        created = [
            r for r in db.scalars(select(AuditRecord)).all() if r.action_type == "alias.create"
        ]
        assert len(created) == (1 if expected else 0)


def test_link_with_redundant_text_saves_no_alias():
    with make_env() as env:
        db = env.session
        customer, page_id, row_id = _seed(db, "Ali", ["Ali bhai"], "ALI  ")
        response = TestClient(app).post(
            f"/pages/{page_id}/rows/{row_id}/customer",
            json={"action": "link", "customer_id": customer.id, "save_alias": True},
        )
        assert response.status_code == 200
        assert response.json()["alias_saved"] is False
        assert _alias_texts(db, customer.id) == ["Ali bhai"]


def test_link_with_new_text_saves_trimmed_alias():
    with make_env() as env:
        db = env.session
        customer, page_id, row_id = _seed(db, "Ali", [], "  Ali Raza ")
        response = TestClient(app).post(
            f"/pages/{page_id}/rows/{row_id}/customer",
            json={"action": "link", "customer_id": customer.id, "save_alias": True},
        )
        assert response.json()["alias_saved"] is True
        assert _alias_texts(db, customer.id) == ["Ali Raza"]
