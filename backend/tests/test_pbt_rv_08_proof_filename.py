"""PBT-RV-8: Proof_Filename is always safe."""
from __future__ import annotations

import re
import unicodedata

from hypothesis import given, strategies as st

from app.reminders.slug import proof_filename

_PATTERN = re.compile(r"reminder-[a-z0-9]+(-[a-z0-9]+)*-proof\.png")

_names = st.one_of(
    st.text(max_size=200),
    st.lists(
        st.sampled_from(
            list("/\\.\"'\x00\x1f\x7f \t\n") + list("احمد علی") + ["😀", "..", "../"]
        ),
        max_size=60,
    ).map("".join),
    st.text(alphabet=st.characters(codec="ascii"), max_size=200),
)
_ids = st.one_of(st.text(max_size=60), st.uuids().map(str))


def _has_ascii_alnum_after_nfkd(text: str) -> bool:
    ascii_text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    return re.search(r"[A-Za-z0-9]", ascii_text) is not None


# Feature: reminders-and-voice, Property 8: Proof_Filename is always safe (PBT-RV-8)
# **Validates: Requirements 4.13, 4.14, 11.20**
@given(name=_names, customer_id=_ids)
def test_proof_filename_is_always_safe(name: str, customer_id: str) -> None:
    fname = proof_filename(name, customer_id)

    assert fname
    assert len(fname) <= 64
    assert _PATTERN.fullmatch(fname)
    assert fname.endswith("-proof.png")
    assert not any(c in fname for c in '/\\"\'')
    assert not any(ord(c) < 32 or ord(c) == 127 or c.isspace() for c in fname)

    if not _has_ascii_alnum_after_nfkd(name):
        if _has_ascii_alnum_after_nfkd(customer_id):
            assert fname != "reminder-customer-proof.png" or "customer" in customer_id.lower()
        else:
            assert fname == "reminder-customer-proof.png"
