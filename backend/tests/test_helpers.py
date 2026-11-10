"""Tests for the shared test helpers."""
import dataclasses
import hashlib
import io

import pytest
from hypothesis import given, strategies as st
from PIL import Image

from app.models.customer import Customer
from ghost_reader import load_bundled_schema
from tests.helpers import (
    PRIMARY_TEST_MODEL,
    FakeReaderFactory,
    RecordingSleeper,
    jpeg_bytes,
    make_env,
    make_settings,
    png_bytes,
    raw_page,
    raw_row,
    rupees_to_paisa,
)


def test_fake_reader_factory_scripts_and_records_calls():
    page = raw_page([raw_row()])
    err = RuntimeError("boom")
    factory = FakeReaderFactory({PRIMARY_TEST_MODEL: [err, page], "fb": [page]})
    schema = load_bundled_schema("khata")

    first = factory(None)
    assert first.model == PRIMARY_TEST_MODEL
    with pytest.raises(RuntimeError):
        first.read(b"x", schema)
    assert factory(PRIMARY_TEST_MODEL).read(b"x", schema) is page
    assert factory("fb").model == "fb"
    assert factory.calls == [PRIMARY_TEST_MODEL, PRIMARY_TEST_MODEL, "fb"]


def test_fake_reader_factory_unscripted_call_raises():
    factory = FakeReaderFactory({"a": [raw_page()]})
    factory("a")
    with pytest.raises(AssertionError):
        factory("a")
    with pytest.raises(AssertionError):
        factory("other")


def test_recording_sleeper_records_without_sleeping():
    sleeper = RecordingSleeper()
    sleeper(2.0)
    sleeper(6.0)
    assert sleeper.waits == [2.0, 6.0]


def test_png_seed_changes_digest():
    a, b = png_bytes(32, 32, seed=1), png_bytes(32, 32, seed=2)
    assert hashlib.sha256(a).digest() != hashlib.sha256(b).digest()
    assert png_bytes(32, 32, seed=1) == a
    assert Image.open(io.BytesIO(a)).size == (32, 32)


@pytest.mark.parametrize("orientation", [1, 3, 6, 8])
def test_jpeg_carries_exif_orientation(orientation):
    image = Image.open(io.BytesIO(jpeg_bytes(40, 20, orientation)))
    assert image.format == "JPEG"
    assert image.getexif()[0x0112] == orientation


def test_raw_page_and_row_builders():
    row = raw_row(amount_text="1,250", box_2d=[0, 0, 500, 500])
    page = raw_page([row], written_total="1250")
    assert row.cells["amount"].text == "1,250"
    assert row.box_2d == [0, 0, 500, 500]
    assert page.rows == [row]
    assert page.written_total.text == "1250"
    assert raw_page().written_total is None


@pytest.mark.parametrize(
    ("text", "paisa"), [("100", 10000), ("1,250", 125000), ("99.50", 9950)]
)
def test_rupees_to_paisa(text, paisa):
    assert rupees_to_paisa(text) == paisa


def test_make_settings_uses_tmp_path_and_is_frozen(tmp_path):
    settings = make_settings(tmp_path, fallback_model=None)
    assert settings.page_image_dir.parent == tmp_path
    assert settings.corrections_dir.parent == tmp_path
    assert settings.fallback_model is None
    assert settings.busy_backoff_seconds == (2.0, 6.0)
    with pytest.raises(dataclasses.FrozenInstanceError):
        settings.busy_retries = 0


@given(st.text(min_size=1, max_size=10))
def test_make_env_gives_each_example_an_empty_database(name):
    with make_env() as env:
        assert env.session.query(Customer).count() == 0
        env.session.add(Customer(name=name))
        env.session.commit()
        assert env.session.query(Customer).count() == 1
