"""Unit tests for reminders/slug.py."""

import re

from app.reminders.slug import content_disposition, customer_slug, proof_filename

_PATTERN = re.compile(r"^reminder-[a-z0-9]+(-[a-z0-9]+)*-proof\.png$")


def test_simple_name():
    assert proof_filename("Ahmed Ali", "c1") == "reminder-ahmed-ali-proof.png"


def test_urdu_name_falls_back_to_customer_id():
    assert customer_slug("احمد علی", "Cust_42") == "cust-42"
    assert proof_filename("احمد علی", "Cust_42") == "reminder-cust-42-proof.png"


def test_emoji_name_and_empty_id_gives_customer():
    assert proof_filename("😀", "") == "reminder-customer-proof.png"


def test_long_name_is_bounded():
    fn = proof_filename("a" * 200, "x")
    assert len(fn) <= 64
    assert _PATTERN.match(fn)


def test_unsafe_characters_removed():
    fn = proof_filename('../a"b\x00/c\\d', "x")
    assert _PATTERN.match(fn)
    assert fn == "reminder-a-b-c-d-proof.png"


def test_content_disposition_inline():
    assert (
        content_disposition("inline", "reminder-a-proof.png")
        == 'inline; filename="reminder-a-proof.png"'
    )


def test_content_disposition_attachment():
    assert content_disposition("attachment", "reminder-a-proof.png") == (
        'attachment; filename="reminder-a-proof.png"; '
        "filename*=UTF-8''reminder-a-proof.png"
    )
