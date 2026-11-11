"""Unit tests for reminders/proof.py."""
from __future__ import annotations

import io

import pytest
from PIL import Image

from app.reminders.proof import ProofRef, parse_page_source, render_proof_png, resolve_proof
from tests.helpers.pages import make_page_with_row

PNG_SIG = b"\x89PNG\r\n\x1a\n"


@pytest.mark.parametrize(
    "source",
    ["manual", "page:x", "page:id:row0", "photo:page3:row7", "page::row1", "page:a:row01", "page:a:row1x", ""],
)
def test_parse_rejects_non_page_sources(source):
    assert parse_page_source(source) is None


def test_parse_accepts_page_source():
    assert parse_page_source("page:abc-123:row7") == ("abc-123", 7)


def test_resolve_none_for_manual_and_malformed(db, image_store):
    assert resolve_proof(db, image_store, "manual") is None
    assert resolve_proof(db, image_store, "page:x") is None


def test_resolve_none_for_missing_page(db, image_store):
    assert resolve_proof(db, image_store, "page:nope:row1") is None


def test_resolve_none_for_missing_row(db, image_store):
    p = make_page_with_row(db, image_store, "png", line_number=1)
    assert resolve_proof(db, image_store, f"page:{p.page_id}:row2") is None


def test_resolve_none_for_missing_image(db, image_store):
    p = make_page_with_row(db, image_store, "png", store_image=False)
    assert resolve_proof(db, image_store, p.source) is None


@pytest.mark.parametrize("fmt", ["png", "jpeg", "webp"])
def test_resolve_and_render_png(db, image_store, fmt):
    p = make_page_with_row(db, image_store, fmt)
    ref = resolve_proof(db, image_store, p.source)
    assert isinstance(ref, ProofRef)
    assert ref.row.id == p.row_id
    png = render_proof_png(image_store, ref)
    assert png.startswith(PNG_SIG)
    assert Image.open(io.BytesIO(png)).format == "PNG"
