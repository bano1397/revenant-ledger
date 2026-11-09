"""PBT-12a: customer create-retrieve round-trip.

Each Hypothesis example builds its own in-memory DB and get_db override.

**Validates: Requirements 1.1, 1.2, 1.3**
"""
from contextlib import contextmanager

from fastapi.testclient import TestClient
from hypothesis import assume, given, settings, strategies as st
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.database import Base, get_db
from app.main import app


@contextmanager
def _client():
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine)()

    def _override():
        yield session

    app.dependency_overrides[get_db] = _override
    try:
        yield TestClient(app)
    finally:
        app.dependency_overrides.clear()
        session.close()
        Base.metadata.drop_all(engine)
        engine.dispose()


@settings(deadline=None)
@given(name=st.text(min_size=1, max_size=200))
def test_pbt_12a_customer_create_retrieve_round_trip(name):
    assume(name.strip())  # empty / whitespace-only names are rejected (see below)
    with _client() as client:
        created = client.post("/customers", json={"name": name})
        assert created.status_code == 201, created.text
        cid = created.json()["id"]
        assert created.json()["name"] == name

        got = client.get(f"/customers/{cid}")
        assert got.status_code == 200, got.text
        assert got.json()["name"] == name  # exact: whitespace and Unicode preserved

        listed = client.get("/customers")
        assert listed.status_code == 200, listed.text
        assert [(c["id"], c["name"]) for c in listed.json()] == [(cid, name)]


@settings(deadline=None)
@given(name=st.text(max_size=50).filter(lambda s: not s.strip()))
def test_pbt_12a_blank_names_rejected_and_nothing_created(name):
    with _client() as client:
        resp = client.post("/customers", json={"name": name})
        assert resp.status_code == 422, resp.text
        listed = client.get("/customers")
        assert listed.status_code == 200
        assert listed.json() == []
