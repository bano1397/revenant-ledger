"""Property 2: matching returns bounded, ordered candidates and links only on exact.

Feature: page-review, Property 2
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from hypothesis import HealthCheck, given, settings, strategies as st

from app.models.customer import Customer, CustomerAlias
from app.services.name_matcher import (
    CustomerDirectory,
    DirectoryEntry,
    match,
    name_key,
    score,
    should_auto_link,
)
from tests.helpers import make_env

_BASE = datetime(2024, 1, 1, tzinfo=timezone.utc)

_TOKENS = ["ali", "ahmed", "ahmad", "khan", "bilal", "sana", "raza", "hussain", "usman"]
_URDU = ["علی", "احمد", "خان", "بلال", "ثنا"]


@st.composite
def _names(draw) -> str:
    pool = st.sampled_from(_TOKENS + _URDU)
    text = " ".join(draw(st.lists(pool, min_size=1, max_size=3)))
    if draw(st.booleans()) and len(text) > 2:  # typo: drop one character
        i = draw(st.integers(0, len(text) - 1))
        text = text[:i] + text[i + 1 :]
    return text


_free_text = st.one_of(_names(), st.text(max_size=12), st.just("..."), st.just("  "))


@st.composite
def _customers(draw) -> list[dict]:
    n = draw(st.integers(0, 9))
    out = []
    for i in range(n):
        out.append(
            {
                "name": draw(_names()),
                "aliases": draw(st.lists(_names(), max_size=2)),
                "deleted": draw(st.booleans()),
                "age": draw(st.integers(0, 4)),  # small range forces creation-time ties
            }
        )
    return out


def _build(db, specs: list[dict]) -> list[Customer]:
    made = []
    for i, spec in enumerate(specs):
        c = Customer(
            id=f"c{i:02d}",
            name=spec["name"],
            deleted=spec["deleted"],
            created_at=_BASE + timedelta(days=spec["age"]),
        )
        for j, alias in enumerate(spec["aliases"]):
            c.aliases.append(
                CustomerAlias(
                    id=f"a{i:02d}{j}",
                    alias=alias,
                    created_at=_BASE + timedelta(minutes=j),
                )
            )
        db.add(c)
        made.append(c)
    db.commit()
    return made


def _reference_scores(text: str, specs: list[dict]) -> dict[str, int]:
    """Best score >= 80 per active customer, computed without the matcher's pruning."""
    key = name_key(text)
    out: dict[str, int] = {}
    if not key:
        return out
    for i, spec in enumerate(specs):
        if spec["deleted"]:
            continue
        best = max(score(key, name_key(s)) for s in [spec["name"], *spec["aliases"]])
        if best >= 80:
            out[f"c{i:02d}"] = best
    return out


def _expected_status(scores: list[int]) -> str:
    ordered = sorted(scores, reverse=True)
    exact = sum(1 for s in ordered if s == 100)
    if exact >= 2:
        return "ambiguous"
    if exact == 1:
        return "exact"
    if len(ordered) >= 2 and ordered[0] - ordered[1] <= 10:
        return "ambiguous"
    if ordered:
        return "probable"
    return "none"


@settings(
    max_examples=80,
    deadline=None,
    suppress_health_check=[HealthCheck.too_slow, HealthCheck.function_scoped_fixture],
)
@given(specs=_customers(), text=_free_text)
def test_matching_properties(specs, text):
    """**Validates: Requirements 4.5, 4.6, 4.7, 4.8, 4.9, 4.10, 4.11, 4.12**"""
    with make_env() as env:
        made = _build(env.session, specs)
        directory = CustomerDirectory.load(env.session)
        created = {c.id: c.created_at for c in made}
        deleted_ids = {c.id for c in made if c.deleted}
        result = match(text, directory)

    cands = result.candidates
    ids = [c.customer_id for c in cands]
    assert len(cands) <= 5
    assert len(set(ids)) == len(ids)
    assert not (set(ids) & deleted_ids)
    for c in cands:
        assert isinstance(c.score, int) and 80 <= c.score <= 100
    for a, b in zip(cands, cands[1:]):
        assert a.score >= b.score
        if a.score == b.score:
            assert _as_utc(created[a.customer_id]) <= _as_utc(created[b.customer_id])

    ref = _reference_scores(text, specs) if text.strip() else {}
    assert result.status == _expected_status(list(ref.values()))
    top = sorted(ref.values(), reverse=True)[:5]
    assert [c.score for c in cands] == top
    for c in cands:
        assert ref[c.customer_id] == c.score

    if result.status == "none" and text.strip():
        assert result.suggestion is not None
        assert result.suggestion.proposed_name == text.strip()
    else:
        assert result.suggestion is None
    assert should_auto_link(result) == (result.status == "exact")
    if result.status == "exact":
        assert cands[0].score == 100


def _as_utc(value: datetime) -> datetime:
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


@settings(max_examples=200, deadline=None)
@given(a=st.text(max_size=15), b=st.text(max_size=15))
def test_score_bounds_and_100_only_for_equal_keys(a, b):
    """**Validates: Requirements 4.5, 4.6**"""
    ka, kb = name_key(a), name_key(b)
    s = score(ka, kb)
    assert isinstance(s, int) and 0 <= s <= 100
    if s == 100:
        assert ka == kb and ka != ""


def _dir(*people: tuple[str, str, int, list[str]]) -> CustomerDirectory:
    entries = []
    for cid, name, age, aliases in people:
        strings = [(name, "name", name_key(name))]
        strings += [(a, "alias", name_key(a)) for a in aliases]
        entries.append(
            DirectoryEntry(cid, name, _BASE + timedelta(days=age), tuple(strings))
        )
    return CustomerDirectory(entries)


def test_blank_or_missing_name_gives_none_without_suggestion():
    d = _dir(("1", "Ali", 0, []))
    for text in (None, "", "   "):
        r = match(text, d)
        assert r.status == "none" and r.candidates == [] and r.suggestion is None
        assert not should_auto_link(r)


def test_punctuation_only_key_is_none_with_suggestion():
    r = match("...", _dir(("1", "Ali", 0, [])))
    assert name_key("...") == ""
    assert r.status == "none"
    assert r.candidates == []
    assert r.suggestion is not None and r.suggestion.proposed_name == "..."


def test_cross_script_matches_only_through_alias():
    without = _dir(("1", "Ali Khan", 0, []))
    assert match("علی خان", without).status == "none"
    with_alias = _dir(("1", "Ali Khan", 0, ["علی خان"]))
    r = match("علی خان", with_alias)
    assert r.status == "exact"
    assert r.candidates[0].matched_via == "alias"
    assert should_auto_link(r)


def test_two_exact_customers_are_ambiguous_and_not_linked():
    r = match("Ali", _dir(("1", "Ali", 0, []), ("2", "ali", 1, [])))
    assert r.status == "ambiguous"
    assert [c.customer_id for c in r.candidates] == ["1", "2"]
    assert not should_auto_link(r)
