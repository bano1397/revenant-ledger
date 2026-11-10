"""Property tests for the MCP tools (Properties 11, 20, 24). No network, no API key."""

from __future__ import annotations

import base64
import binascii
from io import BytesIO

from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st
from PIL import Image

from ghost_reader.mcp_server import (
    MAX_IMAGE_BYTES,
    ReadPageInput,
    ReadPageOutput,
    ValidateSchemaInput,
    read_page_tool,
    validate_schema_tool,
)
from ghost_reader.readers.fake import FakeReader
from ghost_reader.schema import dump_schema_yaml, validate_schema_yaml
from tests.strategies import broken_schemas, raw_pages, register_schemas

BUNDLED = ("khata", "milk_register")
MISSING_DIR = "/nonexistent-ghost-reader-dir-7f3a"


def _png_b64() -> str:
    out = BytesIO()
    Image.new("RGB", (4, 4), "white").save(out, format="PNG")
    return base64.b64encode(out.getvalue()).decode()


GOOD_B64 = _png_b64()
OVERSIZE_B64 = base64.b64encode(b"\0" * (MAX_IMAGE_BYTES + 1)).decode()

_any_chars = st.characters(exclude_categories=[])  # includes surrogates and NUL
_odd_text = st.text(_any_chars, max_size=40)
_plain_text = st.text(max_size=200)


class Spy:
    """Reader factory that counts constructions and keeps the FakeReaders."""

    def __init__(self, page=None) -> None:
        self.page = page
        self.constructions = 0
        self.readers: list[FakeReader] = []

    def __call__(self) -> FakeReader:
        self.constructions += 1
        reader = FakeReader(self.page)
        self.readers.append(reader)
        return reader

    @property
    def read_calls(self) -> int:
        return sum(r.calls for r in self.readers)


def _is_valid_b64(s: str) -> bool:
    try:
        base64.b64decode(s, validate=True)
    except (binascii.Error, ValueError):
        return False
    return True


def _yaml_invalid(text: str) -> bool:
    return validate_schema_yaml(text).schema_ is None


# --- Property 20 -------------------------------------------------------------

_good_image = st.one_of(
    st.builds(lambda: {"image_base64": GOOD_B64}),
    st.builds(lambda: {"image_path": MISSING_DIR + "/ok.png"}),
)
_good_schema = st.sampled_from(BUNDLED).map(lambda n: {"schema_name": n})

_junk_b64 = _odd_text.filter(lambda s: not _is_valid_b64(s))
_unknown_name = _odd_text.filter(lambda s: s not in BUNDLED)
_missing_path = _odd_text.map(lambda s: f"{MISSING_DIR}/{s}")
_bad_yaml = st.one_of(
    broken_schemas().map(lambda t: t[0]),
    _plain_text.filter(_yaml_invalid),
)


@st.composite
def invalid_inputs(draw) -> tuple[ReadPageInput, str | None, str | None]:
    """(input, missing_path_or_None, unknown_name_or_None)."""
    kind = draw(
        st.sampled_from(
            [
                "both_images",
                "no_image",
                "both_schemas",
                "no_schema",
                "unknown_schema",
                "missing_path",
                "junk_b64",
                "oversize_b64",
                "bad_yaml",
            ]
        )
    )
    image = {"image_base64": GOOD_B64}
    schema = {"schema_name": draw(st.sampled_from(BUNDLED))}
    path = name = None
    if kind == "both_images":
        image = {"image_base64": GOOD_B64, "image_path": MISSING_DIR + "/x.png"}
    elif kind == "no_image":
        image = {}
    elif kind == "both_schemas":
        schema = {"schema_name": "khata", "schema_yaml": draw(_plain_text)}
    elif kind == "no_schema":
        schema = {}
    elif kind == "unknown_schema":
        name = draw(_unknown_name)
        schema = {"schema_name": name}
    elif kind == "missing_path":
        path = draw(_missing_path)
        image = {"image_path": path}
    elif kind == "junk_b64":
        image = {"image_base64": draw(_junk_b64)}
    elif kind == "oversize_b64":
        image = {"image_base64": OVERSIZE_B64}
    else:
        schema = {"schema_yaml": draw(_bad_yaml)}
    return ReadPageInput(**image, **schema), path, name


# Feature: ghost-reader, Property 20: Invalid MCP read_page input never reaches the reader
# **Validates: Requirements 12.4, 12.6, 12.7, 12.8**
@settings(max_examples=100, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(invalid_inputs())
def test_invalid_read_page_input_never_reaches_reader(case) -> None:
    inp, path, name = case
    spy = Spy()
    out = read_page_tool(inp, spy)
    assert out.result is None
    assert out.error is not None and out.error.message.strip()
    assert spy.constructions == 0
    assert spy.read_calls == 0
    if name is not None:
        assert all(n in out.error.message for n in BUNDLED)
    if path is not None:
        assert path in out.error.message


# --- Property 24 -------------------------------------------------------------


def _check_validate(text: str) -> bool:
    out = validate_schema_tool(ValidateSchemaInput(schema_yaml=text))
    direct = validate_schema_yaml(text)
    assert out.valid == (out.errors == []) == (direct.schema_ is not None)
    for err in out.errors:
        assert isinstance(err.path, str)
        assert err.message.strip()
    return out.valid


# Feature: ghost-reader, Property 24: validate_schema reports valid exactly when there are no errors
# **Validates: Requirements 12.10**
@given(st.one_of(_plain_text, broken_schemas().map(lambda t: t[0])))
def test_validate_schema_valid_iff_no_errors(text: str) -> None:
    _check_validate(text)


# Feature: ghost-reader, Property 24: validate_schema reports valid exactly when there are no errors
# **Validates: Requirements 12.10**
@given(register_schemas())
def test_validate_schema_accepts_valid_register_schemas(schema) -> None:
    assert _check_validate(dump_schema_yaml(schema)) is True


# --- Property 11 (MCP read_page part) ----------------------------------------


@st.composite
def page_cases(draw):
    """(RawPage, schema selector kwargs) with the page keyed by the schema's columns."""
    if draw(st.booleans()):
        schema = draw(register_schemas())
        page = draw(raw_pages(columns=[c.name for c in schema.columns]))
        return page, {"schema_yaml": dump_schema_yaml(schema)}
    return draw(raw_pages()), {"schema_name": "khata"}


# Feature: ghost-reader, Property 11: A page read only produces proposed rows
# **Validates: Requirements 12.4, 12.6, 12.7, 12.8, 12.10**
@settings(max_examples=100, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(page_cases())
def test_mcp_read_page_rows_are_always_proposed(case) -> None:
    page, schema_kwargs = case
    spy = Spy(page)
    out = read_page_tool(ReadPageInput(image_base64=GOOD_B64, **schema_kwargs), spy)
    assert out.error is None, out.error
    assert out.result is not None
    assert spy.constructions == 1 and spy.read_calls == 1
    assert all(r.status == "proposed" for r in out.result.rows)
    assert ReadPageOutput.model_validate_json(out.model_dump_json()) == out
