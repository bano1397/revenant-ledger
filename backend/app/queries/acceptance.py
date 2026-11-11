"""Validation of any extractor output (real or fake). Never trust the model."""
from __future__ import annotations

from typing import get_args

from app.queries.intent import Intent, IntentKind
from app.services.name_matcher import name_key

_KINDS = frozenset(get_args(IntentKind))


def accept_extracted(obj: object, transcript_key: str) -> Intent | None:
    """Return a safe Intent, or None when the output is unusable."""
    if not isinstance(obj, Intent):
        return None
    if obj.kind not in _KINDS:
        return None
    if obj.kind != "customer_balance":
        return Intent(obj.kind) if obj.customer_name is None else None
    if not isinstance(obj.customer_name, str):
        return None
    key = name_key(obj.customer_name)
    if not key:
        return None
    if f" {key} " not in f" {transcript_key} ":
        return None
    return Intent("customer_balance", key)
