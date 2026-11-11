"""Property test for phone normalisation (pure part).

# Feature: reminders-and-voice, Property 4: Phone normalisation is idempotent, bounded and digit-set independent
# PBT-RV-4

**Validates: Requirements 1.4, 1.5, 11.8**
"""

from __future__ import annotations

from fastapi.testclient import TestClient
from hypothesis import given, strategies as st

from app import dependencies as deps
from app.main import app
from app.models import AuditRecord, Customer, ReminderSettings
from app.reminders.phone import normalise_phone
from tests.helpers import make_env, make_settings

_ARABIC_INDIC = str.maketrans("0123456789", "٠١٢٣٤٥٦٧٨٩")
_EXTENDED = str.maketrans("0123456789", "۰۱۲۳۴۵۶۷۸۹")

_phone_chars = st.sampled_from(list("0123456789+-() \t٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹abc"))
_phone_like = st.text(alphabet=_phone_chars, max_size=25)
_any_text = st.one_of(_phone_like, st.text(max_size=25))


@given(_any_text)
def test_phone_idempotent_bounded_digit_set_independent(raw: str) -> None:
    result = normalise_phone(raw)

    if result is not None:
        assert normalise_phone(result) == result
        assert result.isascii() and result.isdigit()
        assert 8 <= len(result) <= 15
        assert not result.startswith("0")

    assert normalise_phone(raw.translate(_ARABIC_INDIC)) == result
    assert normalise_phone(raw.translate(_EXTENDED)) == result


@given(_any_text)
def test_invalid_phone_is_rejected_by_api_and_changes_nothing(tmp_path_factory, raw: str) -> None:
    """API branch: any input that does not normalise gives 422 INVALID_PHONE."""
    cfg = make_settings(tmp_path_factory.mktemp("rv04"))
    if normalise_phone(raw, cfg.default_country_code) is not None:
        return
    with make_env() as env:
        customer = Customer(name="Ahmed")
        env.session.add(customer)
        env.session.commit()
        app.dependency_overrides[deps.get_settings] = lambda: cfg
        try:
            resp = TestClient(app).put(
                f"/customers/{customer.id}/reminder-settings",
                json={"do_not_remind": True, "phone": raw},
            )
        finally:
            app.dependency_overrides.pop(deps.get_settings, None)
        assert resp.status_code == 422
        assert resp.json()["error_code"] == "INVALID_PHONE"
        assert env.session.get(ReminderSettings, customer.id) is None
        assert env.session.query(AuditRecord).count() == 0
