"""PBT-12e: audit snapshot completeness.

For every mutating action, each field that changed between the pre-action and
post-action state (read through the API, or the DB for soft-deleted rows the
API hides) must appear in the audit record's snapshot_before / snapshot_after
with the matching values, and the record must carry the expected action_type
and actor. Each Hypothesis example builds its own in-memory DB.

**Validates: Requirements 9.1, 9.2, 12.5**
"""
import json
from contextlib import contextmanager

from fastapi.testclient import TestClient
from hypothesis import given, settings, strategies as st
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.database import Base, get_db
from app.main import app
from app.models.customer import Customer
from app.models.entry import Entry

ENTRY_FIELDS = (
    "customer_id", "amount_paisa", "entry_type", "entry_date",
    "source", "status", "notes", "deleted",
)
CUSTOMER_FIELDS = ("name", "deleted")

# --- Strategies --------------------------------------------------------------

_URDU = "احمد علی فاطمہ بی بی کریانہ دودھ چینی نومبر ۰۱۲۳۴۵۶۷۸۹"
_text = st.text(
    alphabet=st.one_of(
        st.characters(blacklist_categories=("Cs", "Cc")),
        st.sampled_from(list(_URDU)),
    ),
    max_size=40,
)
_visible = st.sampled_from(list(_URDU.replace(" ", ""))) | st.characters(
    whitelist_categories=("L", "N")
)
names = st.builds(lambda a, b: a + b, _visible, _text)  # never blank
notes = st.one_of(st.none(), _text)
amounts = st.integers(min_value=1, max_value=10**12)
dates = st.dates().map(lambda d: d.isoformat())
types = st.sampled_from(["udhaar", "jama"])
photo_sources = st.integers(min_value=1, max_value=99).map(lambda n: f"page:{n}")


@st.composite
def entry_fields(draw, source=None):
    return {
        "amount_paisa": draw(amounts),
        "entry_type": draw(types),
        "entry_date": draw(dates),
        "notes": draw(notes),
        "source": source if source is not None else draw(st.one_of(st.just("manual"), photo_sources)),
    }


# --- Harness -----------------------------------------------------------------


class Env:
    def __init__(self, client, session):
        self.client = client
        self.session = session

    # setup helpers
    def customer(self, name="Seed") -> str:
        r = self.client.post("/customers", json={"name": name})
        assert r.status_code == 201, r.text
        return r.json()["id"]

    def entry(self, cid, f, confirmed=False) -> str:
        body = {"customer_id": cid, **f}
        if f["source"] == "manual":
            if confirmed:
                body["initial_status"] = "confirmed"
        else:
            body.update(confidence_amount="high", confidence_type="high", confidence_date="high")
        r = self.client.post("/entries", json=body)
        assert r.status_code == 201, r.text
        eid = r.json()["id"]
        if confirmed and f["source"] != "manual":
            assert self.client.post(f"/entries/{eid}/confirm").status_code == 200
        return eid

    # state readers (API first, DB for rows the API hides once soft-deleted)
    def entry_state(self, eid):
        r = self.client.get(f"/entries/{eid}")
        if r.status_code == 200:
            body = r.json()
            return {k: body[k] for k in ENTRY_FIELDS}
        self.session.expire_all()
        e = self.session.get(Entry, eid)
        return {k: getattr(e, k) for k in ENTRY_FIELDS}

    def customer_state(self, cid):
        r = self.client.get(f"/customers/{cid}")
        if r.status_code == 200:
            body = r.json()
            return {k: body[k] for k in CUSTOMER_FIELDS}
        self.session.expire_all()
        c = self.session.get(Customer, cid)
        return {k: getattr(c, k) for k in CUSTOMER_FIELDS}

    def trail(self, kind, rid):
        r = self.client.get(f"/{kind}/{rid}/audit")
        assert r.status_code == 200, r.text
        return r.json()


def _plain(v):
    return getattr(v, "value", v)


def assert_audited(env, kind, rid, action_type, actor, pre, post, known=()):
    """Latest new `action_type` record covers every changed field."""
    records = [a for a in env.trail(kind, rid) if a["action_type"] == action_type and a["id"] not in known]
    assert records, f"no {action_type} audit record for {rid}"
    rec = records[-1]
    assert rec["actor"] == actor
    assert rec["record_id"] == rid
    before = json.loads(rec["snapshot_before"]) if rec["snapshot_before"] else None
    after = json.loads(rec["snapshot_after"]) if rec["snapshot_after"] else None
    if post is not None:
        assert after is not None
    if pre is None:
        assert before is None
    else:
        assert before is not None
    changed = [k for k in (post or pre) if (pre or {}).get(k) != (post or {}).get(k)]
    for k in changed:
        if pre is not None:
            assert k in before and _plain(before[k]) == pre[k], (k, before, pre)
        if post is not None:
            assert k in after and _plain(after[k]) == post[k], (k, after, post)
    return rec


def seen(env, kind, rid):
    return {a["id"] for a in env.trail(kind, rid)}


@contextmanager
def environment():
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
        yield Env(TestClient(app), session)
    finally:
        app.dependency_overrides.clear()
        session.close()
        Base.metadata.drop_all(engine)
        engine.dispose()


PBT = settings(deadline=None)

# --- Customer actions --------------------------------------------------------


@PBT
@given(name=names)
def test_customer_create_audited(name):
    with environment() as env:
        cid = env.customer(name)
        post = env.customer_state(cid)
        assert post["name"] == name
        assert_audited(env, "customers", cid, "customer.create", "shopkeeper", None, post)


@PBT
@given(old=names, new=names)
def test_customer_update_audited(old, new):
    with environment() as env:
        cid = env.customer(old)
        pre = env.customer_state(cid)
        known = seen(env, "customers", cid)
        assert env.client.patch(f"/customers/{cid}", json={"name": new}).status_code == 200
        post = env.customer_state(cid)
        assert_audited(env, "customers", cid, "customer.update", "shopkeeper", pre, post, known)


@PBT
@given(name=names, f=entry_fields(source="manual"))
def test_customer_delete_audited(name, f):
    with environment() as env:
        cid = env.customer(name)
        env.entry(cid, f, confirmed=True)  # non-zero balance, so force is needed
        pre = env.customer_state(cid)
        known = seen(env, "customers", cid)
        assert env.client.delete(f"/customers/{cid}", params={"force": "true"}).status_code == 204
        post = env.customer_state(cid)
        assert post["deleted"] is True
        assert_audited(env, "customers", cid, "customer.delete", "shopkeeper", pre, post, known)


# --- Entry actions -----------------------------------------------------------


@PBT
@given(name=names, f=entry_fields(), confirmed=st.booleans())
def test_entry_create_audited(name, f, confirmed):
    with environment() as env:
        cid = env.customer(name)
        eid = env.entry(cid, f, confirmed=confirmed and f["source"] == "manual")
        post = env.entry_state(eid)
        manual_confirmed = f["source"] == "manual" and confirmed
        assert post["status"] == ("confirmed" if manual_confirmed else "proposed")
        action = "entry.create_confirmed" if manual_confirmed else "entry.create"
        assert_audited(env, "entries", eid, action, "shopkeeper", None, post)


@PBT
@given(
    f=entry_fields(),
    new=entry_fields(),
    keys=st.sets(st.sampled_from(["amount_paisa", "entry_type", "entry_date", "notes"]), min_size=1),
)
def test_entry_update_audited(f, new, keys):
    with environment() as env:
        eid = env.entry(env.customer(), f)
        pre = env.entry_state(eid)
        known = seen(env, "entries", eid)
        patch = {k: new[k] for k in keys}
        assert env.client.patch(f"/entries/{eid}", json=patch).status_code == 200
        post = env.entry_state(eid)
        assert_audited(env, "entries", eid, "entry.update", "shopkeeper", pre, post, known)


@PBT
@given(f=entry_fields())
def test_entry_confirm_audited(f):
    with environment() as env:
        eid = env.entry(env.customer(), f)
        pre = env.entry_state(eid)
        known = seen(env, "entries", eid)
        assert env.client.post(f"/entries/{eid}/confirm").status_code == 200
        post = env.entry_state(eid)
        assert pre["status"] == "proposed" and post["status"] == "confirmed"
        assert_audited(env, "entries", eid, "entry.confirm", "shopkeeper", pre, post, known)


@PBT
@given(f=entry_fields(source="page:1"))
def test_entry_unconfirm_audited(f):
    with environment() as env:
        eid = env.entry(env.customer(), f, confirmed=True)
        pre = env.entry_state(eid)
        known = seen(env, "entries", eid)
        assert env.client.post(f"/entries/{eid}/unconfirm").status_code == 200
        post = env.entry_state(eid)
        assert pre["status"] == "confirmed" and post["status"] == "proposed"
        assert_audited(env, "entries", eid, "entry.unconfirm", "shopkeeper", pre, post, known)


@PBT
@given(f=entry_fields(), confirmed=st.booleans())
def test_entry_delete_audited(f, confirmed):
    with environment() as env:
        eid = env.entry(env.customer(), f, confirmed=confirmed)
        pre = env.entry_state(eid)
        known = seen(env, "entries", eid)
        assert env.client.delete(f"/entries/{eid}").status_code == 204
        post = env.entry_state(eid)  # falls back to DB: API hides deleted rows
        assert post["deleted"] is True
        assert_audited(env, "entries", eid, "entry.delete", "shopkeeper", pre, post, known)


# --- Merge -------------------------------------------------------------------


@PBT
@given(
    src_name=names,
    tgt_name=names,
    src_entries=st.lists(st.tuples(entry_fields(source="manual"), st.booleans()), max_size=3),
    aliases=st.lists(names, max_size=2, unique_by=lambda s: s.strip()),
)
def test_customer_merge_audited(src_name, tgt_name, src_entries, aliases):
    with environment() as env:
        src = env.customer(src_name)
        tgt = env.customer(tgt_name)
        eids = [env.entry(src, f, confirmed=c) for f, c in src_entries]
        for a in aliases:
            assert env.client.post(f"/customers/{src}/aliases", json={"alias": a}).status_code == 201

        pre_entries = {e: env.entry_state(e) for e in eids}
        pre_src, pre_tgt = env.customer_state(src), env.customer_state(tgt)
        known_e = {e: seen(env, "entries", e) for e in eids}
        known_s, known_t = seen(env, "customers", src), seen(env, "customers", tgt)

        r = env.client.post(
            f"/customers/{src}/merge",
            json={"source_customer_id": src, "target_customer_id": tgt},
        )
        assert r.status_code == 200, r.text

        for e in eids:
            post = env.entry_state(e)
            assert post["customer_id"] == tgt
            assert_audited(env, "entries", e, "entry.reassign", "system", pre_entries[e], post, known_e[e])

        post_src, post_tgt = env.customer_state(src), env.customer_state(tgt)
        assert post_src["deleted"] is True
        assert_audited(env, "customers", src, "customer.delete", "system", pre_src, post_src, known_s)
        rec = assert_audited(env, "customers", tgt, "customer.merge_target", "system", pre_tgt, post_tgt, known_t)
        after = json.loads(rec["snapshot_after"])
        assert after["merged_from"] == src
        assert after["entries_reassigned"] == len(eids)
        assert after["aliases_processed"] == len(aliases)
