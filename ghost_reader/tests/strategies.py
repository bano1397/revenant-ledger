"""Shared Hypothesis strategies. Later tasks extend this module."""

from datetime import date

from hypothesis import strategies as st

_ASCII = "0123456789"
_ARABIC_INDIC = "٠١٢٣٤٥٦٧٨٩"
_EXT_ARABIC_INDIC = "۰۱۲۳۴۵۶۷۸۹"
_DIGIT_SETS = (_ASCII, _ARABIC_INDIC, _EXT_ARABIC_INDIC)


@st.composite
def digit_mixed(draw: st.DrawFn, text: str) -> str:
    """Rewrite each ASCII digit in text into one of three digit sets."""
    out: list[str] = []
    for ch in text:
        if ch in _ASCII:
            digit_set = draw(st.sampled_from(_DIGIT_SETS))
            out.append(digit_set[int(ch)])
        else:
            out.append(ch)
    return "".join(out)


def valid_dates() -> st.SearchStrategy[date]:
    return st.dates(date(1900, 1, 1), date(2100, 12, 31))


def model_env() -> st.SearchStrategy[str | None]:
    """An explicit argument or env value: None, empty, whitespace, or a name."""
    names = st.from_regex(r"[a-z][a-z0-9.\-]{0,20}", fullmatch=True)
    padded = st.builds(
        lambda p, n, s: f"{p}{n}{s}", st.sampled_from(["", " ", "\t"]), names, st.sampled_from(["", " ", "\n"])
    )
    return st.one_of(st.none(), st.just(""), st.sampled_from([" ", "\t", " \n "]), padded)


# --- Register_Schema strategies (Property 16) -------------------------------

_URDU_NAMES = ["تاریخ", "گاہک", "رقم", "نام", "تفصیل", "قسم", "ادائیگی", "مقدار"]
_SAFE_CHARS = st.characters(blacklist_categories=("Cs", "Cc"))
_text = st.text(alphabet=_SAFE_CHARS, min_size=1, max_size=20)
_name_text = st.one_of(_text, st.sampled_from(_URDU_NAMES))


@st.composite
def _columns(draw: st.DrawFn) -> list:
    from ghost_reader.schema import Column, ColumnType

    types = draw(st.lists(st.sampled_from(list(ColumnType)), min_size=1, max_size=8))
    names = draw(st.lists(_name_text, min_size=len(types), max_size=len(types), unique=True))
    money_amount = st.integers(0, 999_999_999_999)
    cols = []
    for name, ctype in zip(names, types, strict=True):
        if ctype is ColumnType.ENUM:
            vals = draw(st.lists(_name_text, min_size=1, max_size=6, unique=True))
            cols.append(Column(name=name, type=ctype, values=vals))
        elif ctype is ColumnType.INTEGER_MONEY:
            cols.append(
                Column(
                    name=name,
                    type=ctype,
                    default=draw(st.none() | money_amount),
                    example=draw(st.none() | money_amount),
                )
            )
        else:
            cols.append(Column(name=name, type=ctype))
    return cols


@st.composite
def register_schemas(draw: st.DrawFn):
    """Generate valid RegisterSchema objects."""
    from ghost_reader.schema import ColumnType, LanguageHint, RegisterSchema

    cols = draw(_columns())
    money = [c.name for c in cols if c.type is ColumnType.INTEGER_MONEY]
    if len(money) > 1:
        total_of = draw(st.sampled_from(money))
    elif money:
        total_of = draw(st.none() | st.just(money[0]))
    else:
        total_of = None
    hints = draw(st.lists(st.sampled_from(list(LanguageHint)), max_size=3, unique=True))
    description = draw(st.none() | st.text(alphabet=_SAFE_CHARS, min_size=0, max_size=200))
    return RegisterSchema(
        name=draw(_name_text),
        description=description,
        columns=cols,
        language_hints=hints,
        total_of=total_of,
    )


# --- Broken schema strategies (Property 15) ---------------------------------

BROKEN_FAULTS = (
    "duplicate_name",
    "invalid_type",
    "enum_no_values",
    "enum_empty_values",
    "enum_duplicate_values",
    "float_money",
    "repeated_hint",
    "too_many_hints",
    "multi_money",
    "empty_columns",
)
_VALID_TYPES = {"text", "integer_money", "date", "enum"}


@st.composite
def broken_schemas(draw: st.DrawFn) -> tuple[str, list[tuple[str, tuple[str, ...]]]]:
    """Return (yaml_text, expected) for a schema with 1 to 4 independent faults.

    expected is a list of (path_prefix, strings_the_message_must_contain), one entry per fault.
    Every fault owns its columns, so faults never mask each other.
    """
    import yaml

    faults = draw(st.lists(st.sampled_from(BROKEN_FAULTS), min_size=1, max_size=4, unique=True))
    empty = "empty_columns" in faults
    if empty:
        # An empty column list leaves nothing else to be faulty except the hints.
        faults = [f for f in faults if f in ("empty_columns", "repeated_hint", "too_many_hints")]

    counter = iter(range(1000))
    suffix = st.sampled_from(["", "_ام", "_رقم"])

    def fresh() -> str:
        return f"c{next(counter)}{draw(suffix)}"

    columns: list[dict] = [] if empty else [{"name": fresh(), "type": "text"}]
    expected: list[tuple[str, tuple[str, ...]]] = []
    top: dict = {"name": "broken"}
    hints: list[str] | None = None
    if empty:
        expected.append(("columns", ()))

    def add(col: dict) -> int:
        columns.append(col)
        return len(columns) - 1

    for fault in faults:
        if fault == "empty_columns":
            continue
        if fault == "duplicate_name":
            name = fresh()
            add({"name": name, "type": "text"})
            idx = add({"name": name, "type": "date"})
            expected.append((f"columns.{idx}.name", (name,)))
        elif fault == "invalid_type":
            name = fresh()
            bad = draw(st.from_regex(r"[a-z_]{3,10}", fullmatch=True).filter(lambda t: t not in _VALID_TYPES))
            idx = add({"name": name, "type": bad})
            expected.append((f"columns.{idx}.type", (name, bad)))
        elif fault.startswith("enum_"):
            name = fresh()
            col: dict = {"name": name, "type": "enum"}
            if fault == "enum_empty_values":
                col["values"] = []
            elif fault == "enum_duplicate_values":
                v = draw(st.sampled_from(["udhaar", "jama", "ادھار"]))
                col["values"] = [v, "other", v]
            idx = add(col)
            expected.append((f"columns.{idx}.values", (name,)))
        elif fault == "float_money":
            name = fresh()
            field = draw(st.sampled_from(["default", "example"]))
            value = draw(st.one_of(st.just(5.0), st.floats(0.01, 1e6, allow_nan=False)))
            idx = add({"name": name, "type": "integer_money", field: value})
            expected.append((f"columns.{idx}.{field}", (name,)))
        elif fault in ("repeated_hint", "too_many_hints"):
            hints = ["urdu", "urdu"] if fault == "repeated_hint" and hints is None else hints
            if fault == "too_many_hints":
                hints = ["urdu", "roman_urdu", "english", "english"]
            expected.append(("language_hints", ()))
        elif fault == "multi_money":
            m1, m2 = fresh(), fresh()
            add({"name": m1, "type": "integer_money"})
            add({"name": m2, "type": "integer_money"})
            mode = draw(st.sampled_from(["missing", "unknown", "not_money"]))
            if mode == "unknown":
                top["total_of"] = "no_such_column"
            elif mode == "not_money":
                top["total_of"] = columns[0]["name"]
            expected.append(("total_of", ()))
    # A float money column plus multi_money would be a second money column: total_of already faulty then.
    money = [c for c in columns if c["type"] == "integer_money"]
    if len(money) > 1 and "total_of" not in top and "multi_money" not in faults:
        top["total_of"] = money[0]["name"]
    top["columns"] = columns
    if hints is not None:
        top["language_hints"] = hints
    # Collapse duplicate expectations for the same location (two hint faults share one location).
    unique = list(dict.fromkeys(expected))
    return yaml.safe_dump(top, allow_unicode=True, sort_keys=False), unique


# --- ReadResult strategies (Property 17) ------------------------------------

_URDU_SNIPPETS = ["۱۲۳۴۵", "نومبر", "علی کا ادھار", "٠١٢٣", "دودھ ۲ کلو", "رقم؟"]
_cell_text = st.one_of(
    st.text(alphabet=_SAFE_CHARS, min_size=0, max_size=40),
    st.sampled_from(_URDU_SNIPPETS),
)
_warning_text = st.one_of(
    st.text(alphabet=_SAFE_CHARS, min_size=1, max_size=300),
    st.sampled_from(_URDU_SNIPPETS),
)
_coord_pool = st.sampled_from([0.0, 1.0, 0.1, 1 / 3, 2 / 3, 0.5, 5e-324, 1e-300, 0.9999999999999999])
_coord = st.one_of(_coord_pool, st.floats(min_value=0.0, max_value=1.0, allow_nan=False, allow_infinity=False))


@st.composite
def _bboxes(draw: st.DrawFn):
    from ghost_reader.models import BBox

    x0, x1 = sorted((draw(_coord), draw(_coord)))
    y0, y1 = sorted((draw(_coord), draw(_coord)))
    return BBox(x_min=x0, y_min=y0, x_max=x1, y_max=y1)


@st.composite
def _cells(draw: st.DrawFn):
    from ghost_reader.models import Cell

    raw = draw(st.none() | _cell_text)
    if draw(st.booleans()):
        return Cell(value=None, confidence="low", unclear=True, raw_text=raw)
    value = draw(st.one_of(_cell_text, st.integers(0, 999_999_999_999)))
    return Cell(value=value, confidence=draw(st.sampled_from(["high", "medium", "low"])), unclear=False, raw_text=raw)


@st.composite
def _arithmetic_flags(draw: st.DrawFn):
    from ghost_reader.models import ArithmeticFlag

    computed = draw(st.integers(0, 10**13))
    written = draw(st.integers(0, 10**13))
    diff = written - computed
    return ArithmeticFlag(
        mismatch=diff != 0,
        computed_total_paisa=computed,
        written_total_paisa=written,
        difference_paisa=diff,
        excluded_row_count=draw(st.integers(0, 10)),
    )


@st.composite
def read_results(draw: st.DrawFn):
    """Generate valid ReadResult objects (0..6 rows, line numbers 1..n)."""
    from ghost_reader.models import ProposedRow, ReadResult

    n_rows = draw(st.integers(0, 6))
    rows = []
    for i in range(1, n_rows + 1):
        names = draw(st.lists(_name_text, min_size=1, max_size=5, unique=True))
        rows.append(
            ProposedRow(
                line_number=i,
                cells={name: draw(_cells()) for name in names},
                bbox=draw(_bboxes()),
                status=draw(st.sampled_from(["proposed", "confirmed", "rejected"])),
                warnings=draw(st.lists(_warning_text, max_size=3)),
            )
        )
    return ReadResult(
        schema_name=draw(_name_text),
        rows=rows,
        arithmetic=draw(st.none() | _arithmetic_flags()),
        model=draw(st.none() | st.text(alphabet=_SAFE_CHARS, min_size=1, max_size=100)),
        warnings=draw(st.lists(_warning_text, max_size=50)),
    )


# --- box_2d strategies (Property 25) ---------------------------------------
_valid_box_ints = st.lists(st.integers(0, 1000), min_size=4, max_size=4)
_junk_member = st.one_of(
    st.just(float("nan")), st.just(float("inf")), st.just(float("-inf")),
    st.booleans(), st.text(max_size=5), st.none(), st.lists(st.integers(), max_size=2),
    st.dictionaries(st.text(max_size=3), st.integers(), max_size=2),
)


@st.composite
def _junk_box_2d(draw: st.DrawFn):
    kind = draw(st.sampled_from(["length", "scalar", "member", "nested"]))
    if kind == "length":
        n = draw(st.sampled_from([0, 1, 2, 3, 5, 6]))
        return draw(st.lists(st.integers(0, 1000), min_size=n, max_size=n))
    if kind == "scalar":
        return draw(st.one_of(st.none(), st.text(max_size=20), st.integers(),
                              st.booleans(), st.dictionaries(st.text(max_size=3),
                                                             st.integers(), max_size=4)))
    vals = draw(_valid_box_ints)
    vals[draw(st.integers(0, 3))] = draw(_junk_member)
    return vals


def raw_box_2d() -> st.SearchStrategy:
    """Wide mix of box_2d-like values: valid, out-of-range, float, inverted, tuple, junk."""
    valid = _valid_box_ints
    out_of_range = st.lists(st.integers(-5000, 5000), min_size=4, max_size=4)
    floats = st.lists(st.floats(-2000, 2000, allow_nan=False, allow_infinity=False),
                      min_size=4, max_size=4)
    inverted = st.tuples(st.integers(501, 1000), st.integers(501, 1000),
                         st.integers(0, 500), st.integers(0, 500)).map(list)
    tuples = valid.map(tuple)
    return st.one_of(valid, out_of_range, floats, inverted, tuples, _junk_box_2d())


# --- raw bbox strategies (Property 9) ---------------------------------------
BBOX_KEYS = ("x_min", "y_min", "x_max", "y_max")
_finite_coord = st.one_of(
    st.floats(min_value=0.0, max_value=1.0, allow_nan=False, allow_infinity=False),
    st.floats(min_value=-10.0, max_value=10.0, allow_nan=False, allow_infinity=False),
    st.sampled_from([0, 1, -1, 2, 0.0, 1.0, -0.0, 1e308, -1e308, 10**30, -(10**30), 5e-324]),
    st.integers(-5, 5),
)
_bad_coord = st.one_of(
    st.just(float("nan")), st.just(float("inf")), st.just(float("-inf")),
    st.none(), st.booleans(), st.text(max_size=5), st.just("0.5"),
    st.lists(st.integers(), max_size=2), st.just(b"1"),
)


@st.composite
def _four_coords(draw: st.DrawFn):
    """Four coordinates, mostly finite, sometimes with one bad member."""
    vals = [draw(_finite_coord) for _ in range(4)]
    if draw(st.integers(0, 3)) == 0:
        vals[draw(st.integers(0, 3))] = draw(_bad_coord)
    return vals


def raw_bboxes() -> st.SearchStrategy:
    """Wide mix of raw bbox inputs: mappings, 4-lists/tuples, short, missing keys, junk."""
    mapping = _four_coords().map(lambda v: dict(zip(BBOX_KEYS, v, strict=True)))
    missing = st.tuples(_four_coords(), st.integers(0, 3)).map(
        lambda t: {k: v for i, (k, v) in enumerate(zip(BBOX_KEYS, t[0], strict=True)) if i != t[1]}
    )
    seq = _four_coords().flatmap(lambda v: st.sampled_from([list(v), tuple(v)]))
    short = st.lists(_finite_coord, max_size=3)
    junk = st.one_of(
        st.none(), st.booleans(), st.integers(), st.floats(), st.text(max_size=10),
        st.binary(max_size=4), st.just({}), st.just(float("nan")),
        st.dictionaries(st.text(max_size=3), st.integers(), max_size=3),
    )
    return st.one_of(mapping, mapping, seq, seq, missing, short, junk)


# --- raw cell / column strategies (Property 8) ------------------------------
from dataclasses import dataclass  # noqa: E402
from typing import Any  # noqa: E402


@dataclass(frozen=True)
class FakeRawCell:
    """Tiny stand-in for readers.base.RawCell (arrives in task 8.3): text + confidence."""

    text: str | None
    confidence: Any = None


_ENUM_VALUES = ["udhaar", "jama", "ادھار", "جمع"]
_NEAR_MISS_ENUM = ["Udhaar", "JAMA", " jama", "jama ", "udhar", "", "udhaar,jama", "ادھار "]
_VALID_MONEY_TEXT = st.one_of(
    st.integers(0, 9_999_999_999).map(str),
    st.integers(0, 9_999_999_999).map(lambda n: f"Rs. {n:,}/-"),
    st.integers(0, 99_999).flatmap(lambda n: digit_mixed(str(n))),
)
_BAD_MONEY_TEXT = st.sampled_from(["-500", "12.5", "abc", "Rs", "", "  ", "1e5", "٥٠٠-", "۱۲.۵", "10000000000000"])
_VALID_DATE_TEXT = st.one_of(
    st.dates(date(1990, 1, 1), date(2099, 12, 31)).map(lambda d: d.isoformat()),
    st.dates(date(1990, 1, 1), date(2099, 12, 31)).map(lambda d: f"{d.day}/{d.month}/{d.year}"),
    st.sampled_from(["5 نومبر 2024", "۱۲ نومبر ۲۰۲۴", "12 November 2024", "3 Nov", "Nov 3"]),
)
_BAD_DATE_TEXT = st.sampled_from(["31/02/2024", "yesterday", "13/13/2024", "", "  ", "؟", "5 Foo 2024", "1/1/24"])
_JUNK_TEXT = st.one_of(
    st.text(alphabet=_SAFE_CHARS, max_size=30),
    st.sampled_from(["", " ", "\t", "؟؟", "???", "unclear", "علی", "0", "None"]),
)
_VALID_TEXT = st.text(alphabet=_SAFE_CHARS, min_size=1, max_size=30).filter(lambda s: s.strip() != "")

_confidence = st.one_of(
    st.sampled_from(["high", "medium", "low"]),
    st.sampled_from(["HIGH", "Medium", "LOW", " high", "high ", "hi", "", "certain"]),
    st.none(),
    st.integers(-3, 3),
    st.booleans(),
    st.floats(allow_nan=True),
    st.text(max_size=8),
    st.lists(st.integers(), max_size=2),
)


def columns() -> st.SearchStrategy:
    """Column objects of every type; enums carry values; money may carry a default."""
    from ghost_reader.schema import Column, ColumnType

    money = st.builds(
        lambda d: Column(name="amount", type=ColumnType.INTEGER_MONEY, default=d),
        st.none() | st.integers(0, 999_999_999_999),
    )
    enum = st.builds(
        lambda vals: Column(name="type", type=ColumnType.ENUM, values=vals),
        st.lists(st.sampled_from(_ENUM_VALUES), min_size=1, max_size=4, unique=True),
    )
    return st.one_of(
        st.just(Column(name="customer", type=ColumnType.TEXT)),
        st.just(Column(name="date", type=ColumnType.DATE)),
        money,
        enum,
    )


def raw_cells() -> st.SearchStrategy:
    """Raw reader cells (or None): null/blank/valid/junk/near-miss text, any confidence."""
    text = st.one_of(
        st.none(),
        st.sampled_from(["", " ", "\n"]),
        _VALID_TEXT,
        _VALID_MONEY_TEXT,
        _BAD_MONEY_TEXT,
        _VALID_DATE_TEXT,
        _BAD_DATE_TEXT,
        st.sampled_from(_ENUM_VALUES),
        st.sampled_from(_NEAR_MISS_ENUM),
        _JUNK_TEXT,
    )
    return st.one_of(st.none(), st.builds(FakeRawCell, text, _confidence))


# --- non-image input strategies (Property 18) -------------------------------
_MAX_IMAGE_BYTES = 10_485_760
_SUPPORTED_SIGS = (b"\xff\xd8\xff", b"\x89PNG\r\n\x1a\n")


def _is_supported_sig(data: bytes) -> bool:
    return data.startswith(_SUPPORTED_SIGS) or (data[:4] == b"RIFF" and data[8:12] == b"WEBP")


def _tiny_image(fmt: str) -> bytes:
    from io import BytesIO

    from PIL import Image

    out = BytesIO()
    Image.new("RGB", (8, 8), (10, 200, 30)).save(out, format=fmt)
    return out.getvalue()


_OTHER_HEADERS = (b"GIF87a", b"GIF89a", b"BM", b"II*\x00", b"MM\x00*", b"%PDF-1.7\n")


def _oversize(prefix: bytes, extra: int) -> bytes:
    """Built cheaply: a small prefix plus zero padding past the 10 MB limit."""
    return prefix + b"\0" * (_MAX_IMAGE_BYTES + extra - len(prefix))


def non_image_bytes() -> st.SearchStrategy[bytes]:
    """Bytes prepare_image must reject: empty, junk, other formats, text, corrupt, oversize."""
    junk = st.binary(min_size=1, max_size=256).filter(lambda b: not _is_supported_sig(b))
    others = st.tuples(st.sampled_from(_OTHER_HEADERS), st.binary(max_size=128)).map(lambda t: t[0] + t[1])
    text = st.text(min_size=1, max_size=100).map(lambda s: s.encode("utf-8"))
    # Truncation keeps at most half the file: dropping only a trailing EOI/IEND still decodes.
    sample = {f: _tiny_image(f) for f in ("JPEG", "PNG", "WEBP")}
    truncated = st.tuples(st.sampled_from(sorted(sample)), st.integers(0, 10**6)).map(
        lambda t: sample[t[0]][: t[1] % (len(sample[t[0]]) // 2)]
    )

    def corrupt(t: tuple[str, int]) -> bytes:
        data = bytearray(sample[t[0]])
        # Overwrite the body after the signature with 0xFF, keeping the header intact.
        for i in range(16, len(data)):
            data[i] = 0xFF
        return bytes(data)

    corrupted = st.tuples(st.sampled_from(sorted(sample)), st.just(0)).map(corrupt)
    oversize = st.tuples(
        st.sampled_from((b"", b"\xff\xd8\xff", b"\x89PNG\r\n\x1a\n", b"%PDF-")), st.integers(1, 3)
    ).map(lambda t: _oversize(t[0], t[1]))
    return st.one_of(st.just(b""), junk, others, text, truncated, corrupted, oversize)
# --- RawPage strategies (task 8.3) -------------------------------------------
_JUNK_STATUS = st.one_of(
    st.none(), st.sampled_from(["confirmed", "rejected", "proposed", "done", ""]),
    st.integers(), st.booleans(), st.text(max_size=8),
)
_DEFAULT_RAW_COLUMNS = ["date", "customer", "item", "amount", "type"]


@st.composite
def raw_pages(draw: st.DrawFn, columns: list[str] | None = None):
    """RawPage with 0..8 rows keyed by the given column names (default khata columns)."""
    from ghost_reader.readers.base import RawCell, RawPage, RawRow

    cols = list(columns) if columns is not None else _DEFAULT_RAW_COLUMNS

    def to_raw(c) -> RawCell:
        if c is None:
            return RawCell()
        return RawCell(text=c.text, confidence=c.confidence)

    cell = raw_cells().map(to_raw)
    rows = []
    for _ in range(draw(st.integers(0, 8))):
        cells = {name: draw(cell) for name in cols}
        rows.append(
            RawRow(
                cells=cells,
                box_2d=draw(raw_box_2d()),
                bbox=draw(st.none() | raw_bboxes()),
                status=draw(_JUNK_STATUS),
            )
        )
    return RawPage(rows=rows, written_total=draw(st.none() | cell))
