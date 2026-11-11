"""Unit tests for the Fallback_Parser (Req 8.1-8.9, 9.18)."""
from __future__ import annotations

import ast
import time
from pathlib import Path

import pytest

from app.queries import fallback_parser as fp_module
from app.queries.fallback_parser import FallbackParser
from app.services.name_matcher import name_key

P = FallbackParser()


def kind(text: str) -> str:
    return P.parse(text).intent.kind


@pytest.mark.parametrize(
    "text,name,family",
    [
        ("Ahmed ka kitna baqi hai?", name_key("Ahmed"), "roman_urdu"),
        ("Ahmed ka kitna udhaar hai", name_key("Ahmed"), "roman_urdu"),
        ("Ahmed ka kitna udhar hai", name_key("Ahmed"), "roman_urdu"),
        ("Ahmed ka kitni bakaya he", name_key("Ahmed"), "roman_urdu"),
        ("Ali Raza ka balance kitna hai", "ali raza", "roman_urdu"),
        ("Bilal ka hisaab", "bilal", "roman_urdu"),
        ("Bilal se kitna lena hai", "bilal", "roman_urdu"),
        ("احمد کا کتنا ادھار ہے", name_key("احمد"), "urdu"),
        ("احمد کا کتنا باقی ہے؟", name_key("احمد"), "urdu"),
        ("احمد کا حساب", name_key("احمد"), "urdu"),
        ("احمد سے کتنا لینا ہے", name_key("احمد"), "urdu"),
        ("how much does Ahmed owe me", name_key("Ahmed"), "english"),
        ("How much does Ahmed owe?", name_key("Ahmed"), "english"),
        ("Ahmed balance", name_key("Ahmed"), "english"),
        ("what does Ahmed owe", name_key("Ahmed"), "english"),
    ],
)
def test_customer_balance_phrases(text, name, family):
    r = P.parse(text)
    assert r.intent.kind == "customer_balance"
    assert r.intent.customer_name == name
    assert r.family == family


@pytest.mark.parametrize(
    "text,expected",
    [
        ("kul kitna udhaar hai", "total_outstanding"),
        ("total baqi", "total_outstanding"),
        ("سب کا کل ادھار", "total_outstanding"),
        ("کل کتنا ادھار ہے", "total_outstanding"),
        ("total outstanding", "total_outstanding"),
        ("how much is owed in total", "total_outstanding"),
        ("sab se purana udhaar", "top_overdue"),
        ("kis ka udhaar sab se purana hai", "top_overdue"),
        ("سب سے پرانا ادھار", "top_overdue"),
        ("oldest debts", "top_overdue"),
        ("who owes the longest", "top_overdue"),
    ],
)
def test_no_name_phrases(text, expected):
    r = P.parse(text)
    assert r.intent.kind == expected
    assert r.intent.customer_name is None


@pytest.mark.parametrize(
    "text",
    [
        "  AHMED   ka   kitna   baqi   hai  ",
        "Ahmed ka kitna baqi hai.",
        "Ahmed ka kitna baqi hai؟",
        "ahmed KA KITNA BAQI HAI?",
    ],
)
def test_noise_ignored(text):
    assert P.parse(text).intent == P.parse("Ahmed ka kitna baqi hai").intent


def test_name_containing_grammar_words_returned_whole():
    assert P.parse("Ali ka hai ka kitna udhaar hai").intent.customer_name == "ali ka hai"
    assert P.parse("how much does Dr owe owe").intent.customer_name == "dr owe"


def test_empty_name_is_unknown():
    assert kind("ka kitna udhaar hai") == "unknown"
    assert kind("how much does owe") == "unknown"
    assert kind("balance") == "unknown"


@pytest.mark.parametrize("text", ["", "   ", "Ali ne 500 diye", "hello world", "؟?."])
def test_unknown(text):
    r = P.parse(text)
    assert r.intent.kind == "unknown" and r.intent.customer_name is None
    assert r.family is None


def test_extract_matches_parse():
    assert P.extract("oldest debts").kind == "top_overdue"


def test_totality_on_hostile_input():
    for text in ("x" * 100_000, "\x00\x01\x02 ka kitna udhaar hai", "\ud800 balance", "ka " * 5000):
        assert isinstance(P.parse(text).intent.kind, str)


def test_ten_thousand_chars_within_200ms():
    text = "ahmed " * 1666 + "ka kitna udhaar hai"
    start = time.perf_counter()
    P.parse(text[:10_000])
    assert time.perf_counter() - start < 0.2


def test_module_is_offline_and_env_free():
    tree = ast.parse(Path(fp_module.__file__).read_text(encoding="utf-8"))
    imported = {
        n.module if isinstance(n, ast.ImportFrom) else a.name
        for n in ast.walk(tree)
        if isinstance(n, (ast.Import, ast.ImportFrom))
        for a in (n.names if isinstance(n, ast.Import) else [None])
    }
    assert not {"os", "socket", "httpx", "requests", "urllib.request"} & imported
    names = {n.id for n in ast.walk(tree) if isinstance(n, ast.Name)}
    attrs = {n.attr for n in ast.walk(tree) if isinstance(n, ast.Attribute)}
    assert not ({"environ", "getenv"} & (names | attrs))
