# Design Document: Ghost Reader

## Overview

Ghost Reader is a standalone Python 3.12+ package (tested on 3.14) that turns a photo of a handwritten register page plus a YAML Register_Schema into a typed `ReadResult` of Proposed_Rows. It has no dependency on the Revenant Ledger app. The host app (or the MCP server) owns persistence.

The design rests on five ideas:

1. **The model reads, deterministic code decides.** Gemini only returns raw text per cell, a self-reported confidence, and a row box. Every money, date, enum, confidence, box and status rule is enforced by pure Python functions after the model call. This keeps the risky part (the model) small and the testable part (everything else) large.
2. **Never invent a value.** Any failure to parse, validate or locate produces `value=None, unclear=True, confidence="low"` with the original text kept in `raw_text`. No defaults, no clamping of money, no nearest-date repair.
3. **Money is an integer paisa, strictly.** `StrictInt` fields reject floats (including `5.0`), and the only path from text to paisa is integer multiplication.
4. **Rows are proposals.** A page read can only produce `proposed` rows. The only way to get `confirmed` or `rejected` is the separate Human decision API.
5. **One shared Digit_Normaliser.** Money and dates call the same function, so the digit sets can never drift apart.

### Research notes and decisions

- **Gemini vision with structured output.** Gemini 2.5 Flash accepts image input and can be asked for a JSON response constrained by a schema (`response_mime_type="application/json"` plus a `response_schema`), via the `google-genai` SDK ([Gemini structured output docs](https://ai.google.dev/gemini-api/docs/structured-output), [image understanding docs](https://ai.google.dev/gemini-api/docs/image-understanding)). The SDK schema is a hint, not a guarantee, so we still validate the response with Pydantic (Req 3.8, 3.9). Gemini returns bounding boxes natively as `box_2d = [y_min, x_min, y_max, x_max]` with integers on a 0 to 1000 scale, and is most accurate in that format ([Gemini object detection docs](https://ai.google.dev/gemini-api/docs/image-understanding)). The reader therefore asks for `box_2d` in exactly that native format. A pure Python function converts it to our 0 to 1 `BBox` shape (divide by 1000, reorder to x_min, y_min, x_max, y_max) before the existing sanitiser runs (Req 7). Content was rephrased for compliance with licensing restrictions.
- **Model choice is configurable.** Day-1 testing with `gemini-3.8-flash` gave 57% amount accuracy on Urdu-script pages (100% on Roman Urdu and English). The model name is therefore read from `GHOST_READER_MODEL`, with the default defined once in `config.py`, so models can be compared on real pages without code changes. See the Known limitation note below.
- **MCP server.** The official Python MCP SDK provides `FastMCP`, which registers tools from typed functions and serves over stdio ([MCP Python SDK](https://github.com/modelcontextprotocol/python-sdk)). Tool input and output are Pydantic models, which matches Req 12.5. Content was rephrased for compliance with licensing restrictions.
- **Kiro Power.** A Power is a directory with `POWER.md` and an `mcp.json` that declares the server command, args and env names. Env values use `${GEMINI_API_KEY}` placeholders so no value is stored.
- **YAML.** `yaml.safe_load` (PyYAML) gives `MarkedYAMLError.problem_mark.line` for 1-based line numbers (add 1) (Req 1.7). Serialising uses `yaml.safe_dump(..., allow_unicode=True, sort_keys=False)` so Urdu text survives the round trip (Req 1.9).
- **Image handling.** Pillow decodes the image, detects the real format from content, and `ImageOps.exif_transpose` applies EXIF orientation 2 to 8. Format detection is by `Image.format`, never by file name.
- **Strict integers.** Pydantic v2 `StrictInt` rejects `float` (including `5.0`) and `bool` in both Python and JSON modes.
- **Network guard in tests.** A `pytest` autouse fixture patches `socket.socket.connect` to raise a clear error, which satisfies Req 14.5 and 14.6.
- **Date ambiguity.** For numeric dates like `12/11/2024`, South Asian convention is day first. The parser uses day/month/year and never guesses between orders. `2024-11-12` (year first, four digits) is also accepted.

## Architecture

### Package layout

```
ghost_reader/                    # repo-level folder, own pyproject.toml
  pyproject.toml
  POWER/                         # Kiro Power (POWER.md, mcp.json)
  src/ghost_reader/
    __init__.py
    errors.py                    # error hierarchy
    config.py                    # DEFAULT_MODEL (only place the model literal appears), resolve_model()
    digits.py                    # Digit_Normaliser
    money.py                     # Money_Text_Parser
    dates.py                     # Date_Parser, formatter
    schema.py                    # Register_Schema, Schema_Validator, serialiser
    models.py                    # Cell, BBox, ProposedRow, ReadResult, ArithmeticFlag, ...
    images.py                    # image validation + EXIF
    readers/
      base.py                    # PageReader protocol, RawPage, RawRow, RawCell
      gemini.py                  # GeminiReader
      fake.py                    # FakeReader
    boxes.py                     # box_2d_to_bbox() converter + bounding box sanitiser
    cells.py                     # raw cell -> Cell normalisation
    arithmetic.py                # Arithmetic_Checker
    pipeline.py                  # read_page()
    decisions.py                 # Human decision API
    bundled.py                   # list_bundled_schemas(), load_bundled_schema()
    schemas/khata.yaml
    schemas/milk_register.yaml
    mcp_server.py                # ghost-reader-mcp
  tests/
```

The package name `ghost_reader` never imports anything from the Revenant Ledger `app` package (Req 14.1). A test scans every file for such imports.

### Data flow

```mermaid
flowchart TD
    A[image bytes + Register_Schema + optional year] --> B[images.validate_and_orient]
    B -->|error| E1[ImageError: nothing sent, nothing saved]
    B --> C[PageReader.read]
    C -->|GeminiReader or FakeReader| D[RawPage: raw rows, raw written total]
    C -->|ReadError / ConfigError| E2[error, no partial result]
    D --> F0[boxes.box_2d_to_bbox: /1000 and reorder, None if malformed]
    F0 --> F[boxes.sanitise_bbox per row: clamp, swap, or full page]
    D --> G[cells.normalise per cell]
    G --> G1[Money_Text_Parser]
    G --> G2[Date_Parser]
    G --> G3[enum check]
    G1 --> H
    G2 --> H
    G3 --> H
    F --> H[sort by y_min, stable; assign line numbers; status = proposed]
    H --> I[Arithmetic_Checker]
    I --> J[ReadResult]
    J --> K[Host app / MCP client shows rows for review]
    K --> L[decisions.decide confirm or reject]
    L --> M[new ProposedRow with status confirmed or rejected]
```

```mermaid
sequenceDiagram
    participant Client as MCP client (Kiro)
    participant MCP as ghost-reader-mcp
    participant P as pipeline.read_page
    participant R as GeminiReader
    participant G as Gemini API
    Client->>MCP: read_page(image, schema)
    MCP->>MCP: check inputs (one image source, one schema source)
    MCP->>P: read_page(bytes, schema, reader)
    P->>P: validate image, apply EXIF
    P->>R: read(image, schema)
    R->>G: prompt + image (60 s timeout, model from config)
    G-->>R: JSON (rows with box_2d on 0-1000)
    R->>R: validate with Pydantic
    R-->>P: RawPage
    P->>P: normalise cells, convert box_2d then sanitise boxes, order, total check
    P-->>MCP: ReadResult (all rows proposed)
    MCP-->>Client: JSON
```

### Key design decisions

| Decision | Rationale |
| --- | --- |
| Reader returns text, pipeline parses | The same parsing runs for Gemini and Fake, so tests exercise the real rules. |
| Model asked for native `box_2d` (0-1000, `[y_min, x_min, y_max, x_max]`), converted in plain Python | Gemini is most accurate in its native format; conversion is a pure, testable function, and the existing sanitiser stays the single safety net. |
| Model name resolved in one place (`config.py`) | Urdu-script accuracy was 57% on day 1; models must be swappable by env var, and the literal must not be scattered. |
| `RawPage` fields are loose (`Any`) for box and status | Req 7.6/7.7 and 8.3 say bad box or status data must be repaired or discarded per row, not fail the page. Strict validation of the whole response is kept for structure only (Req 3.9). |
| Pipeline is a plain function taking a `PageReader` | Easy to inject `FakeReader`; no globals. |
| Errors are exceptions, results are values | A failed read raises; it never returns a half-built `ReadResult` (Req 10.6). |
| No database code in the package | Req 8.7: zero writes during read or decision. |
| `FakeReader` takes a `RawPage` and an optional spy counter | Tests can assert "reader not called" for rejected inputs (Req 4, 12). |
| Unclear is derived, not trusted | After normalisation, `unclear == (value is None)` always holds. |

## Components and Interfaces

### Config (`config.py`)

```python
DEFAULT_MODEL = "gemini-3.8-flash"      # the ONLY occurrence of the model literal in src/
MODEL_ENV_VAR = "GHOST_READER_MODEL"

def resolve_model(explicit: str | None = None, env: Mapping[str, str] | None = None) -> str:
    """Precedence: explicit argument > GHOST_READER_MODEL > DEFAULT_MODEL.
    A None, empty or whitespace-only value at any level is treated as not set.
    The result is stripped."""
```

`env` defaults to `os.environ`. The model name is not a secret, but it is never logged together with any key and never appears in error text beyond the name itself. No other module, prompt, test fixture inside `src/`, README snippet in `src/`, or default argument may repeat the literal; they import `DEFAULT_MODEL` or call `resolve_model`.

### Digit_Normaliser (`digits.py`)

```python
def normalise_digits(text: str) -> str:
    """Map U+0660..U+0669 and U+06F0..U+06F9 to ASCII 0-9, digit by digit.
    All other characters, including ASCII digits, are unchanged."""
```

Implemented with a single `str.maketrans` table of 20 entries. Pure, total, length-preserving. Used by both `money.py` and `dates.py` (Req 2.4, 6.1).

### Money_Text_Parser (`money.py`)

```python
MAX_PAISA = 999_999_999_999

class MoneyParse(BaseModel):          # frozen
    paisa: int | None                 # None when unclear
    raw_text: str

def parse_money_text(text: str | None) -> MoneyParse: ...
```

Algorithm, all in integer arithmetic:

1. If `text` is `None` → unclear.
2. `normalise_digits(text)`.
3. Remove Currency_Markers with one regex, longest first: `rs\.` and `rs` (case-insensitive), `روپے`, `/-`. Then `strip()` whitespace.
4. Remove thousands separators `,` and `،`.
5. If the result is empty or not `str.isascii() and str.isdigit()` → unclear. This rejects letters, `.`, `-` (so negatives, Req 2.9), and decimals.
6. `paisa = int(digits) * 100`. If `paisa > MAX_PAISA` → unclear (Req 2.8). 9,999,999,999 rupees gives 999,999,999,900 and is accepted; 10,000,000,000 is not.

Unclear results carry no number; the cell layer sets `confidence="low"` and keeps `raw_text`.

### Date_Parser (`dates.py`)

```python
class DateParse(BaseModel):
    iso: str | None                   # "YYYY-MM-DD" or None when unclear
    raw_text: str

def parse_date_text(text: str | None, default_year: int | None = None) -> DateParse: ...
def format_iso(d: datetime.date) -> str: ...      # always YYYY-MM-DD, 4-digit year
```

Steps:

1. `normalise_digits(text)`, lowercase, strip. Empty → unclear.
2. Tokenise on whitespace, `/`, `-`, `.`, `،`, `,`. Try, in order:
   - ISO shape `YYYY-MM-DD` (four-digit first number).
   - Numeric `D/M/Y` or `D/M` (day first).
   - Day + month name (+ optional year), in either order of day and month name.
3. Month names come from three tables: Urdu script (`جنوری … دسمبر`, including common variants such as `نومبر`), Roman Urdu (`janwari, farwari, march, april, mai, jun, julai, agast, sitambar, aktoobar, navambar, disambar` plus common spellings), and English (full and three-letter, case-insensitive). An unknown month name → unclear.
4. Year: a four-digit year is used as written. If the year is missing, use `default_year` when supplied (Req 6.5), otherwise unclear (Req 6.6). A two-digit year in the form D/M/YY or D-M-YY means 2000 + YY (Req 6.11); any other two-digit year is unclear.
5. Build with `datetime.date(y, m, d)`. `ValueError` (31 November, 29 February in a non-leap year) → unclear. Nothing is adjusted (Req 6.7).
6. Any exception path ends in unclear; the parser never raises on text input (Req 6.8).

`format_iso` uses `f"{d.year:04d}-{d.month:02d}-{d.day:02d}"`, so the round trip holds for years 1900 to 2100 (Req 6.10).

### Register_Schema and Schema_Validator (`schema.py`)

```python
class ColumnType(StrEnum): TEXT="text"; INTEGER_MONEY="integer_money"; DATE="date"; ENUM="enum"
class LanguageHint(StrEnum): URDU="urdu"; ROMAN_URDU="roman_urdu"; ENGLISH="english"

class Column(BaseModel):  # extra="forbid"
    name: str                       # 1..64
    type: ColumnType
    values: list[str] | None        # enum only, 1..100 unique items, each 1..64
    default: StrictInt | None       # money only; any non-int rejected (Req 2.3)
    example: StrictInt | None

class RegisterSchema(BaseModel):    # extra="forbid"
    name: str                       # 1..100
    description: str | None         # <= 200 for bundled use
    columns: list[Column]           # 1..50, unique names (case-sensitive)
    language_hints: list[LanguageHint]   # 0..3, no repeats
    total_of: str | None            # required if >1 money column

def validate_schema_yaml(text: str) -> SchemaValidation: ...
def dump_schema_yaml(schema: RegisterSchema) -> str: ...

class SchemaValidation(BaseModel):
    schema_: RegisterSchema | None
    errors: list[SchemaError]       # SchemaError(path: str, message: str, line: int | None)
```

Validation order in `validate_schema_yaml`:

1. Size and shape checks: empty, over 100 KB (102,400 bytes of UTF-8), or non-mapping top level → one error stating which (Req 1.11).
2. `yaml.safe_load`. A `MarkedYAMLError` yields one error with `line = problem_mark.line + 1` (Req 1.7).
3. `RegisterSchema.model_validate(data)`. All Pydantic errors are collected and mapped to `SchemaError(path="columns.2.type", ...)` (Req 1.8). Duplicate-name, enum-values, language-hint, and `total_of` rules are `model_validator`s that add their errors without short-circuiting.
4. If any error exists, `schema_` is `None`. A partially valid schema is never returned (Req 1.5, 1.6, 9.9).

Money-column rule: with exactly one money column, `total_of` is optional and defaults to that column. With more than one, `total_of` must name a money column (Req 9.9).

#### Enum aliases (written words for enum values)

- **Field.** `Column.aliases: dict[str, list[str]] | None = None`. Enum columns only; `aliases` on any other Column_Type is a validation error naming the column (Req 1.13). Every key must be one of `column.values`; each alias is 1 to 64 characters (Req 1.12).
- **Match key.** `_match_key(s) = s.strip().casefold()`. A `model_validator` rejects an alias whose key repeats any other alias of the same column (across all values), or equals the key of a different allowed value. An alias equal to its own value is allowed. Errors are collected with the other validators, path `columns.N.aliases.<value>` (Req 1.8, 1.12).
- **YAML.** `dump_schema_yaml` writes `aliases` only when set, so schemas without aliases serialise unchanged and the round-trip (Req 1.9) keeps aliases, including Urdu script.
- **Cells.** `cells._parse_value` for enum builds a lookup `{_match_key(v): v for v in values} ∪ {_match_key(a): v for v, as in aliases for a in as}` and returns the allowed value for `_match_key(text)`, or `None` (unclear, `low`). A mapped cell keeps the reader's confidence (after the Req 5.5 check) and sets `raw_text` to the text exactly as returned, so the host can show what was written (Req 5.4, 5.9). The `unclear == (value is None)` invariant is unchanged; `raw_text` may now be non-null on a clear enum cell.
- **Prompt.** `build_prompt` adds the schema `description` (when present) and, per enum value, a line such as `udhaar — written as: udhaar, udhar, baqi, …`. The instruction to copy each value exactly as written stays; the model is not asked to map words (Req 3.16).
- **khata.yaml.** Entry type aliases as listed in Req 11.10. `diya` is deliberately absent because it is ambiguous, so it stays unclear (Req 11.11).

### PageReader, RawPage (`readers/base.py`)

```python
class RawCell(BaseModel):
    text: str | None = None
    confidence: Any = None            # validated later, may be missing or junk

class RawRow(BaseModel):
    cells: dict[str, RawCell]         # keyed by column name
    box_2d: Any = None                # Gemini native [y_min, x_min, y_max, x_max], 0-1000; list, None, junk
    bbox: Any = None                  # optional already-0..1 box (FakeReader convenience); dict, list, None, junk
    status: Any = None                # ignored and discarded (Req 8.3)

class RawPage(BaseModel):
    rows: list[RawRow]
    written_total: RawCell | None = None

class PageReader(Protocol):
    def read(self, image: bytes, schema: RegisterSchema) -> RawPage: ...
```

### GeminiReader (`readers/gemini.py`)

```python
class GeminiReader:
    def __init__(self, api_key: str | None = None, model: str | None = None,
                 timeout_s: float = 60.0, client_factory=...): ...
    model: str                         # resolved: explicit arg > GHOST_READER_MODEL > DEFAULT_MODEL
    def read(self, image: bytes, schema: RegisterSchema) -> RawPage: ...
```

- **Model.** `self.model = resolve_model(model)`. Blank `GHOST_READER_MODEL` falls back to `DEFAULT_MODEL`. The pipeline records `reader.model` (if the reader has one) in `ReadResult.model`.
- **Key handling.** The key is read from `os.environ["GEMINI_API_KEY"]` at construction or first `read`. Missing, empty, or whitespace-only → `ConfigError("GEMINI_API_KEY is not set")` before any client is built, so zero network calls (Req 3.4). The key is held privately, never logged, never put into exception text. All error messages pass through `redact(text, key)`.
- **Prompt.** Built from the schema: column names, types, enum values, language hints. It tells the model to return `null` for anything unreadable and never to guess, to report each line's location as `box_2d` in Gemini's native format `[y_min, x_min, y_max, x_max]` with integers from 0 to 1000 (normalised to page height for y and page width for x), to report confidence as `high`, `medium` or `low`, and to include the written page total if present (Req 3.6, 3.7).
- **Request.** Image part plus prompt, `response_mime_type="application/json"`, a JSON schema derived from `RawPage`. The response schema declares per row a `box_2d` array of 4 integers (not our own 0..1 `bbox`), the cells, and the optional written total. The model's `box_2d` is stored as-is in `RawRow.box_2d`; conversion happens later in `boxes.box_2d_to_bbox`, not in the reader.
- **Response.** `RawPage.model_validate_json(response.text)`. Failure → `ReadError(kind="invalid_response", details=...)` with no partial rows (Req 3.8, 3.9).
- **Failures.** One attempt, no retry, 60 s timeout. Exceptions map to `ReadError(kind=...)` where kind is exactly `timeout`, `rate_limit`, `authentication`, `network`, `busy` (HTTP 503) or `model_unavailable` (HTTP 404) (Req 3.10). `invalid_response` and `too_many_rows` are raised elsewhere.
- **Network scope.** Only the Gemini client is used; no other HTTP code exists in the package (Req 3.11).
- The `google-genai` import is inside the class, so importing `ghost_reader` works without network or key.

### FakeReader (`readers/fake.py`)

```python
class FakeReader:
    def __init__(self, page: RawPage | None = None, error: Exception | None = None): ...
    calls: int          # incremented on each read()
    def read(self, image: bytes, schema: RegisterSchema) -> RawPage: ...
```

Returns the configured `RawPage` or raises the configured error. No network (Req 3.5). A `RawRow` may carry either `box_2d` (0-1000, native order) or an already-0..1 `bbox`. `FakeReader` also exposes a `model` attribute (default `None`). Because `RawPage` is loose, tests can feed junk boxes, NaN, bad confidences, bad enum values and stray `status` values.

### Image handling (`images.py`)

```python
MAX_IMAGE_BYTES = 10 * 1024 * 1024
SUPPORTED = ("JPEG", "PNG", "WEBP")

def prepare_image(data: bytes) -> bytes: ...   # returns upright image bytes
```

1. `len == 0` → `ImageError("empty", supported formats listed)`.
2. `len > 10,485,760` → `ImageError("too_large", "10 MB limit")`. Exactly 10,485,760 is accepted.
3. `Image.open(BytesIO(data))`; `UnidentifiedImageError` or format not in `SUPPORTED` → `ImageError("unsupported_format", ...)`. Format comes from content.
4. `im.load()`; any decode error (truncated, corrupt) → `ImageError("undecodable", "retake the photo")`.
5. For JPEG with EXIF orientation 2 to 8, apply `ImageOps.exif_transpose` and re-encode as JPEG. Orientation missing, 1, or outside 1 to 8 → original bytes returned unchanged (Req 4.5, 4.6).

All checks run before `PageReader.read`, so a rejected image never reaches the reader.

### Cell normalisation and Bounding box sanitiser (`cells.py`, `boxes.py`)

```python
def normalise_cell(raw: RawCell | None, column: Column, default_year: int | None) -> Cell: ...
def box_2d_to_bbox(box_2d: Any) -> dict[str, float] | None: ...   # pure, in boxes.py
def sanitise_bbox(raw: Any) -> tuple[BBox, bool]: ...    # (box, location_known)
```

`box_2d_to_bbox` rules (pure, never raises):

1. Input must be a `list` or `tuple` of exactly four elements. Each element must be an `int` or `float` that is not a `bool` and is finite (`math.isfinite`). Anything else (wrong length, `None`, strings, bools, NaN, ±inf, nested values, non-sequences) returns `None`.
2. Otherwise, with `box_2d = [y_min, x_min, y_max, x_max]`, return `{"x_min": x_min/1000, "y_min": y_min/1000, "x_max": x_max/1000, "y_max": y_max/1000}`. Values outside 0..1000 are not touched here, so they become out-of-range floats (for example `-50` becomes `-0.05`, `1200` becomes `1.2`). Inverted pairs are not touched either.
3. Clamping (Req 7.4) and swapping (Req 7.5) stay in `sanitise_bbox`. A `None` result is treated by the sanitiser as a missing box: full page and a "line location unknown" warning (Req 7.6, 7.7).

Pipeline use: if `RawRow.box_2d` is not `None`, `raw_box = box_2d_to_bbox(row.box_2d)`; otherwise `raw_box = row.bbox`. Then `sanitise_bbox(raw_box)`. If `box_2d` is present but malformed, the row gets the full-page box and the warning; the fallback `bbox` is not consulted, so a bad model box is never silently replaced.

`normalise_cell` rules:

- No reading, or `text is None` → `Cell(value=None, unclear=True, confidence="low", raw_text=raw.text)` (Req 5.3, 5.8).
- Type-specific parse: money via `parse_money_text`, date via `parse_date_text`, enum via exact membership in `column.values`, text passes through (blank after strip counts as no reading). A failed parse → unclear, `low` (Req 5.4, 5.6, 2.7).
- Enum aliases: see "Enum aliases" under `schema.py`; enum matching uses the strip + casefold key against values and aliases (Req 5.9).
- Confidence: kept only if exactly `"high"`, `"medium"` or `"low"` (case-sensitive); otherwise `low`, with value and unclear flag unchanged (Req 5.5). Unclear cells are always forced to `low`.
- `raw_text` is set on every unclear cell to the exact text the reader returned, or `None`.
- Invariant: `unclear == (value is None)`.

`sanitise_bbox` rules:

1. `raw` must be a mapping with `x_min, y_min, x_max, y_max` (a list of exactly four numbers is also accepted in that order). Fewer than four coordinates, `None`, wrong shape, or any non-finite or non-numeric coordinate (NaN, ±inf, `None`, strings, bools) → full page box, `location_known=False` (Req 7.6, 7.7).
2. Otherwise clamp each coordinate to `[0, 1]` (Req 7.4), then swap offending pairs (Req 7.5). Clamping runs before swapping, and order within each step is independent per coordinate.
3. The pipeline adds one warning to the row, `"line location unknown"`, when `location_known` is false.

### Arithmetic_Checker (`arithmetic.py`)

```python
def check_total(rows: list[ProposedRow], schema: RegisterSchema,
                written_total: RawCell | None) -> tuple[ArithmeticFlag | None, list[str]]: ...
def compare_totals(amounts: Sequence[int], written_total: int, excluded: int = 0) -> ArithmeticFlag: ...
```

- No money column → `(None, [])` (Req 9.8).
- Total column = `schema.total_of` or the sole money column.
- Written total parsed with `parse_money_text`. Unreadable or unclear → `(None, ["page total was not read"])`; rows untouched (Req 9.6).
- Otherwise `computed = sum(values of non-unclear money cells)`, `difference = written - computed`, `mismatch = computed != written`, `excluded_row_count` = rows with an unclear money cell (Req 9.1 to 9.4, 9.7).
- Pure integer arithmetic. The function never writes to rows (Req 9.10).

### Read pipeline (`pipeline.py`)

```python
class ReadRequest(BaseModel):
    image: bytes
    schema_: RegisterSchema
    year: int | None = None

def read_page(image: bytes, schema: RegisterSchema, reader: PageReader,
              year: int | None = None) -> ReadResult: ...
```

Steps: `prepare_image` → `reader.read` → for each raw row: normalise every schema column (missing column → unclear cell), convert `box_2d` with `box_2d_to_bbox` when present (else use `bbox`) and then sanitise the box, ignore any `status` → stable sort by `bbox.y_min` ascending, with the reader's order breaking ties (Req 7.8) → assign `line_number = 1..n` (Req 10.5) → set `status="proposed"` → `check_total` → build `ReadResult`.

Extras:
- Zero rows → warning `"no rows were found"` (Req 10.3).
- More than 200 rows from the reader → `ReadError(kind="too_many_rows")`; not truncated silently.
- Warnings are capped at 50 entries and 300 characters each (extra warnings are merged into a final `"N more warnings omitted"` entry).
- Any exception from steps 1 and 2 propagates; nothing partial is returned (Req 10.6).

### Human decision API (`decisions.py`)

```python
Decision = Literal["confirm", "reject"]

def decide(row: ProposedRow, decision: Decision, cells: dict[str, CellInput] | None = None) -> ProposedRow: ...
```

- `row.status != "proposed"` → `DecisionError("already decided")` (Req 8.5).
- `reject` → returns `row.model_copy(update={"status": "rejected"})`.
- `confirm` → caller-supplied cells (defaulting to the row's cells) are re-validated against the schema column types. Any cell that is `unclear`, missing, or invalid → `DecisionError` listing every offending field (Req 8.6). On success returns a new row with `status="confirmed"` and the supplied values, confidence `high` for human-entered values.
- The original row object is never mutated (models are frozen; Req 8.4).
- No I/O at all (Req 8.7). `decide` takes the `RegisterSchema` too, so it can validate field types.

### Bundled schemas (`bundled.py`)

```python
def list_bundled_schemas() -> BundledList     # items + errors
def load_bundled_schema(name: str) -> RegisterSchema
```

Reads `khata.yaml` and `milk_register.yaml` via `importlib.resources`, validates each, and returns valid ones. A missing or invalid file is left out of `items` and appears in `errors` with the schema name (Req 11.9). Descriptions are 1 to 200 characters.

`khata.yaml`: columns `date` (date), `customer` (text), `item` (text), `amount` (integer_money), `type` (enum `udhaar`, `jama`); hints `urdu, roman_urdu, english`.
`milk_register.yaml`: columns `date` (date), `customer` (text), `litres` (text, read as a quantity string), `amount` (integer_money); same hints.

### MCP server (`mcp_server.py`)

Built with `FastMCP("ghost-reader-mcp")`, stdio transport, console script `ghost-reader-mcp = ghost_reader.mcp_server:main`.

Exactly three tools. Tool parameters are flat, so the generated input schema has each field at the top level and no wrapper object. Each parameter is `Annotated` with a pydantic `Field(description=...)`, so the schema documents it:

```python
def read_page(image_path: str | None = None, image_base64: str | None = None,
              schema_name: str | None = None, schema_yaml: str | None = None,
              year: int | None = None) -> ReadPageOutput: ...
def list_schemas() -> ListSchemasOutput: ...
def validate_schema(schema_yaml: str) -> ValidateSchemaOutput: ...
```

`ReadPageInput` and `ValidateSchemaInput` stay as internal Pydantic models. The FastMCP wrappers build them from the flat parameters and call the plain functions `read_page_tool(inp, reader_factory)` and `validate_schema_tool(inp)`, which keeps the logic unit-testable. Outputs are Pydantic models:

```python
class ReadPageInput(BaseModel):
    image_path: str | None = None
    image_base64: str | None = None
    schema_name: str | None = None
    schema_yaml: str | None = None
    year: int | None = None

class ReadPageOutput(BaseModel):
    result: ReadResult | None
    error: ToolError | None

class ListSchemasOutput(BaseModel):
    schemas: list[SchemaInfo]       # name, description
    errors: list[str]

class ValidateSchemaInput(BaseModel):  schema_yaml: str
class ValidateSchemaOutput(BaseModel): valid: bool; errors: list[SchemaError]

class ToolError(BaseModel): type: str; message: str
```

`read_page` order of checks (every failure returns before any reader is created, so Gemini is never called, Req 12.6 to 12.8):

1. Exactly one image source and exactly one schema source.
2. Resolve schema: bundled name (unknown → error listing all names) or inline YAML (validated, failure → error).
3. Resolve image: path (missing or unreadable → error naming path) or base64 (decode failure or over 10 MB decoded → error).
4. Construct `GeminiReader`; missing key → `ConfigError` mapped to "GEMINI_API_KEY is missing" (Req 12.12).
5. `read_page(...)`; return `ReadResult` as JSON.

A single wrapper catches everything else and returns `ToolError(type="internal_error", message=redact("<class name>: <text>"))`; an `ImageError` returns `type="invalid_image"`. `redact` removes the key value from any text (Req 12.9).

Startup: building the `FastMCP` app does not touch the key or network, so tools list immediately. If the key is absent, `main()` writes `"warning: GEMINI_API_KEY is not set; read_page will fail"` to stderr and continues (Req 12.11, 13.8). stdout stays clean for the protocol.

### Kiro Power packaging (`POWER/`)

```
POWER/
  POWER.md      # name, description (<=300 chars), >=3 keywords, tool usage, proposed-only notice,
                # GEMINI_API_KEY named as required, GHOST_READER_MODEL named as optional, one khata worked example
  mcp.json      # {"mcpServers": {"ghost-reader-mcp": {"command": "ghost-reader-mcp", "args": [],
                #   "env": {"GEMINI_API_KEY": "${GEMINI_API_KEY}",
                #           "GHOST_READER_MODEL": "${GHOST_READER_MODEL}"}}}}   # model is optional
```

`pyproject.toml`:

- `requires-python = ">=3.12"`.
- Runtime dependencies with bounded versions: `pydantic>=2.7,<3`, `pyyaml>=6,<7`, `pillow>=10,<13`, `google-genai>=1,<2`, `mcp>=1,<2`.
- Test extras: `pytest>=8,<10`, `hypothesis>=6.100,<7`.
- `[project.scripts] ghost-reader-mcp = "ghost_reader.mcp_server:main"`.
- Package data includes `schemas/*.yaml`.

`POWER.md` and `mcp.json` name `GEMINI_API_KEY` and contain no value. `GHOST_READER_MODEL` is listed in both as optional with only a `${GHOST_READER_MODEL}` placeholder; an unset or blank variable means the default model, so the server starts either way. The repo `.env.example` lists `GEMINI_API_KEY=` with an empty value and `GHOST_READER_MODEL=` with an empty value, plus a comment that blank means the package default (the default name is not repeated there, so the literal stays in `config.py` only).

### Known limitation / evaluation

Day-1 testing with the default model read amounts correctly on only 57% of Urdu-script pages, versus 100% on Roman Urdu and English pages. Urdu-script money is therefore the weakest path. Low-confidence and unclear flagging, the arithmetic check against the written total, and mandatory human review (every row is `proposed`) matter most for Urdu. The configurable `GHOST_READER_MODEL` and the `model` field in `ReadResult` exist so different models can be compared on real pages without code changes. This is a measured result from manual testing, not something the automated suite verifies.

## Data Models

All are Pydantic v2 models, `frozen=True`, `extra="forbid"` unless noted.

```python
Confidence = Literal["high", "medium", "low"]
RowStatus  = Literal["proposed", "confirmed", "rejected"]
PaisaInt   = Annotated[StrictInt, Field(ge=0, le=999_999_999_999)]

class BBox(BaseModel):
    x_min: float = Field(ge=0, le=1)
    y_min: float = Field(ge=0, le=1)
    x_max: float = Field(ge=0, le=1)
    y_max: float = Field(ge=0, le=1)
    # model_validator: x_min <= x_max and y_min <= y_max
    # allow_inf_nan=False on every field

class Cell(BaseModel):
    value: str | PaisaInt | None      # str for text/date(ISO)/enum, int paisa for money
    confidence: Confidence
    unclear: bool
    raw_text: str | None = None
    # model_validator: unclear == (value is None); unclear => confidence == "low"
    # money columns: value must be int, never float (StrictInt in the union, smart mode off -> left_to_right)

class ProposedRow(BaseModel):
    line_number: int = Field(ge=1)
    cells: dict[str, Cell]            # keyed by column name
    bbox: BBox
    status: RowStatus = "proposed"
    warnings: list[Annotated[str, Field(min_length=1, max_length=300)]] = []

class ArithmeticFlag(BaseModel):
    mismatch: bool
    computed_total_paisa: StrictInt
    written_total_paisa: StrictInt
    difference_paisa: StrictInt       # written - computed
    excluded_row_count: int = Field(ge=0)
    # model_validator: mismatch == (difference_paisa != 0), difference == written - computed

class ReadResult(BaseModel):
    schema_name: str = Field(min_length=1, max_length=100)
    rows: list[ProposedRow] = Field(max_length=200)
    arithmetic: ArithmeticFlag | None = None
    model: str | None = Field(default=None, min_length=1, max_length=100)   # model name used, for comparing models; null for FakeReader
    warnings: list[Annotated[str, Field(min_length=1, max_length=300)]] = Field(default=[], max_length=50)
    # model_validator: line numbers are 1..n in order
```

Notes:

- `ReadResult.model` is optional metadata holding only the model name (never a key). It is a plain optional string, so the JSON round-trip (Property 17) and all existing constraints are unaffected; the generator for `read_results()` includes both `None` and name strings.
- A `Cell` for a money column holds an integer paisa. The pipeline builds it from the parser output, and `ReadResult.model_validate_json` re-checks it, so a JSON `1250.0` is rejected (Req 2.2).
- `Cell.value` type is checked against the column type by the pipeline and by `decide`. A model-level check is not possible without the schema, so the schema-aware check lives in a helper `validate_cell_for_column(cell, column)`.
- Float money rejection at the schema level: `Column.default` and `Column.example` are `StrictInt`, and the error path names the column and field (Req 2.3). For read output, the `ReadResult` validator error includes the row, column and field path; `validate_cell_for_column` raises with the column name.

### Error hierarchy (`errors.py`)

```python
class GhostReaderError(Exception): ...
class ConfigError(GhostReaderError): ...                 # missing key
class ImageError(GhostReaderError):  code: Literal["empty","too_large","unsupported_format","undecodable"]
class ReadError(GhostReaderError):   kind: Literal["timeout","rate_limit","authentication","network","busy","model_unavailable","invalid_response","too_many_rows"]
class DecisionError(GhostReaderError): fields: list[str]
class SchemaValidationError(GhostReaderError): errors: list[SchemaError]
```

Messages never contain the API key.

## Correctness Properties

*A property is a characteristic or behavior that should hold true across all valid executions of a system-essentially, a formal statement about what the system should do. Properties serve as the bridge between human-readable specifications and machine-verifiable correctness guarantees.*

### Reflection and consolidation

Consolidations made after the prework:

- 1.9 and 1.10 merge into one schema round-trip property.
- 1.5, 1.6, 1.8 and 9.9 merge into one "invalid schemas are rejected with all errors" property.
- 2.2 and 2.3 merge into one float-rejection property. 2.1 is implied by it and by the money-text properties.
- 2.4, 2.5 and 2.6 merge into one money-text property. 2.7, 2.8 and 2.9 merge into one "unparseable money is unclear" property.
- 5.1 to 5.8 merge into one cell-normalisation property, with enum and confidence handled as sub-cases of the same generator.
- 6.1, 6.4, 6.9 and 6.10 merge into one date round-trip plus digit-set property. 6.5 and 6.6 merge into one year-handling property.
- 7.1 to 7.7 merge into one box-sanitising property (plus the exact-clamp and swap rules inside it), and 7.8 with 10.5 form one ordering property.
- 8.1, 8.2, 8.3 and 12.10 merge into one "always proposed" property.
- 9.1 to 9.5 merge into one mismatch property. 9.7 and 9.10 merge into one exclusion property.
- 3.3 and 12.9 merge into one "no secret in errors" property.
- Added later (appended as Properties 25 to 27 so earlier numbering and tags are unchanged): the `box_2d` conversion (25), the end-to-end box range property for arbitrary `box_2d` (26, which extends Property 9 to the new input path), and model resolution precedence (27).

### Property 1: Money columns reject every float

*For any* Python float value (including NaN, positive and negative infinity, negative zero, and integral floats such as `5.0`) supplied as a Money_Column cell value, or as a `default` or `example` of a money column, validation SHALL fail with an error that names the column, and no previously stored value SHALL change.

**Validates: Requirements 2.2, 2.3, 15.1**

### Property 2: Money text converts to exact integer paisa

*For any* integer rupee amount `n` from 0 to 9,999,999,999, any per-digit choice of ASCII, Arabic-Indic or Persian/Urdu digits, optional thousands separators (`,` or `،`), and any combination of Currency_Markers (`Rs`, `rs.`, `RS`, `روپے`, `/-`) with surrounding whitespace, `parse_money_text` SHALL return the integer `n * 100`.

**Validates: Requirements 2.1, 2.4, 2.5, 2.6, 15.10**

### Property 3: Unparseable or out-of-range money is unclear and never guessed

*For any* text that, after digit normalisation and marker stripping, is empty, has no digit, contains a character other than ASCII digits and thousands separators (including a minus sign or a decimal point), or converts to more than 999,999,999,999 paisa, `parse_money_text` SHALL return `paisa=None`, retain the original text in `raw_text`, and the resulting Cell SHALL have `unclear=True`, `value=None` and `confidence="low"`.

**Validates: Requirements 2.7, 2.8, 2.9**

### Property 4: Digit_Normaliser is digit-wise and leaves other characters alone

*For any* string, `normalise_digits` SHALL map each character in U+0660 to U+0669 and U+06F0 to U+06F9 to the ASCII digit of the same value, SHALL leave every other character unchanged, and SHALL preserve length. As a consequence, *for any* ASCII digit string rewritten with a per-digit mix of the three digit sets, normalising yields the original ASCII string.

**Validates: Requirements 2.4, 6.1**

### Property 5: Date format and parse round-trip, independent of digit set

*For any* valid date with a year from 1900 to 2100, `parse_date_text(format_iso(d))` SHALL return `format_iso(d)` (four-digit year, two-digit month, two-digit day), and *for any* per-digit rewriting of that text in ASCII, Arabic-Indic or Persian/Urdu digits, the parse result SHALL be identical.

**Validates: Requirements 6.1, 6.4, 6.9, 6.10, 15.6**

### Property 6: Month names map to the right month

*For any* valid day, month and year, and any spelling of that month from the Urdu, Roman Urdu or English tables (full name or three-letter English abbreviation, in any letter case), `parse_date_text` SHALL return the date with that month number.

**Validates: Requirements 6.2, 6.3**

### Property 7: Year handling and invalid dates never invent a value

*For any* valid day and month written without a year, `parse_date_text(text, default_year=y)` SHALL equal the parse of the same text with `y` written in, and `parse_date_text(text, default_year=None)` SHALL be unclear. *For any* day, month and year that do not form a real calendar date, and *for any* arbitrary text, the result SHALL be either unclear or a valid ISO date, and no exception SHALL escape.

**Validates: Requirements 6.5, 6.6, 6.7, 6.8**

### Property 8: Cell normalisation always yields a consistent Cell

*For any* raw cell (text or null, confidence of any type or missing, text matching or not matching the column type, or no reading at all) and any column, `normalise_cell` SHALL return a Cell where: confidence is exactly one of `high`, `medium`, `low`; `unclear` is true if and only if `value` is null; an unclear Cell has confidence `low` and `raw_text` equal to the exact text the reader returned (or null); an enum value outside the allowed list is unclear; a confidence that is not exactly one of the three strings becomes `low` without changing value or the unclear flag; and no default value is ever filled in.

**Validates: Requirements 5.1, 5.2, 5.3, 5.4, 5.5, 5.6, 5.7, 5.8**

### Property 9: Bounding boxes are always valid

*For any* raw bounding box (finite or non-finite coordinates, out of range, inverted, missing, null, short lists, non-numeric values), the sanitised BBox SHALL have every coordinate in the closed range 0 to 1, `x_min <= x_max` and `y_min <= y_max`. *For any* finite input with at least four coordinates, each out-of-range coordinate SHALL be clamped to 0 or 1 and each inverted pair SHALL be swapped. *For any* input with fewer than four coordinates or any non-finite or non-numeric coordinate, the box SHALL be the full page `{0, 0, 1, 1}` and the row SHALL carry exactly one "line location unknown" warning.

**Validates: Requirements 7.1, 7.2, 7.3, 7.4, 7.5, 7.6, 7.7, 15.2**

### Property 10: Rows are ordered by sanitised y_min and numbered from 1

*For any* FakeReader page with raw boxes, the returned rows SHALL be sorted by `y_min` ascending after sanitising, rows with equal `y_min` SHALL keep the reader's original order, and line numbers SHALL be exactly 1, 2, ..., n in that order.

**Validates: Requirements 7.8, 10.5**

### Property 11: A page read only produces proposed rows

*For any* FakeReader output with 0 to 100 rows, including rows that carry an arbitrary `status` value of any type, every row in the ReadResult SHALL have status `proposed`; this SHALL also hold for rows returned by the MCP `read_page` tool.

**Validates: Requirements 8.1, 8.2, 8.3, 12.10, 15.4**

### Property 12: Arithmetic mismatch if and only if sum differs from written total

*For any* list of 0 to 100 integer paisa amounts and any integer Written_Total, `compare_totals` SHALL return `mismatch=True` if and only if the sum of the amounts differs from the Written_Total, with `difference_paisa = written - computed` (negative when the sum exceeds the total, 0 when equal), and every numeric field SHALL be an `int`.

**Validates: Requirements 9.1, 9.2, 9.3, 9.4, 9.5, 15.3**

### Property 13: Unclear amounts are excluded and counted, and rows are never changed

*For any* set of rows with a mix of clear and unclear money cells and a readable Written_Total, `check_total` SHALL sum only the clear amounts, SHALL set `excluded_row_count` to the number of rows with an unclear money cell (0 if none), and the rows SHALL be equal before and after the check even when `mismatch` is true.

**Validates: Requirements 9.1, 9.7, 9.10**

### Property 14: Human decisions follow the proposed-only state machine

*For any* proposed row and any valid decision, `decide` SHALL return a new row with status `confirmed` or `rejected` and the supplied cell values, and the original row SHALL be equal to its earlier copy. *For any* row whose status is not `proposed`, `decide` SHALL raise and return no row. *For any* `confirm` where some cells are unclear, missing or invalid for their column type, `decide` SHALL raise an error listing exactly those fields and return no row.

**Validates: Requirements 8.4, 8.5, 8.6**

### Property 15: Invalid schemas are rejected with every error and no object

*For any* YAML document built by injecting one or more independent errors into a valid schema (a duplicated column name, an invalid column type, an enum column without values or with repeated values, a repeated language hint, more than one money column with a missing or non-money `total_of`), `validate_schema_yaml` SHALL return `schema_=None` and an error list that contains one entry per injected error, each with the path of the offending field, naming the duplicated column or the invalid type where applicable.

**Validates: Requirements 1.5, 1.6, 1.8, 9.9**

### Property 16: Register_Schema serialise and parse round-trip

*For any* valid Register_Schema, including Urdu-script column names and enum values, `validate_schema_yaml(dump_schema_yaml(s))` SHALL yield no errors and a Register_Schema equal to `s`, and applying dump and parse a second time SHALL again give an equal schema.

**Validates: Requirements 1.1, 1.9, 1.10, 15.5**

### Property 17: ReadResult JSON round-trip

*For any* valid ReadResult, including unclear markers, per-field confidence values and integer paisa amounts, `ReadResult.model_validate_json(r.model_dump_json())` SHALL equal `r` in every field.

**Validates: Requirements 10.4, 15.7**

### Property 18: Non-image input is rejected before the reader is called

*For any* byte string that is empty, longer than 10,485,760 bytes, or not a decodable JPEG, PNG or WebP image (including truncated valid images), `read_page` SHALL raise an `ImageError` and the reader's call count SHALL remain 0.

**Validates: Requirements 4.2, 4.3, 4.4, 4.7**

### Property 19: Reader failures never yield a partial result

*For any* reader failure (a `ReadError` of any kind, a response that is not valid JSON, or a response that fails Pydantic validation), `read_page` SHALL raise an error and SHALL NOT return a ReadResult with any rows.

**Validates: Requirements 3.9, 10.6**

### Property 20: Invalid MCP read_page input never reaches the reader

*For any* combination of image and schema sources other than exactly one image source and exactly one schema source, and *for any* undecodable base64, unknown schema name, missing path, or invalid inline YAML, the `read_page` tool SHALL return a structured error and the reader factory SHALL NOT be invoked.

**Validates: Requirements 12.6, 12.7, 12.8**

### Property 21: Blank API key fails fast with no network

*For any* value of `GEMINI_API_KEY` that is unset, empty, or made only of whitespace, constructing or using `GeminiReader` SHALL raise `ConfigError` naming the variable, and the client factory SHALL NOT be called.

**Validates: Requirements 3.4, 12.12**

### Property 22: Errors never contain the API key

*For any* non-blank key value and any exception text that embeds that key, the error text produced by `GeminiReader` and by the MCP tool wrapper SHALL NOT contain the key.

**Validates: Requirements 3.3, 12.9**

### Property 23: Prompt carries the whole schema

*For any* valid Register_Schema, the prompt built by `GeminiReader` SHALL contain every column name, every Column_Type, every enum value and every Language_Hint of that schema.

**Validates: Requirements 3.6**

### Property 24: validate_schema reports valid exactly when there are no errors

*For any* YAML text, the `validate_schema` tool SHALL return `valid=True` if and only if its error list is empty, and every error SHALL carry a field path and a description.

**Validates: Requirements 12.4**

### Property 25: box_2d converts to the correct 0..1 box

*For any* four integers `y_min, x_min, y_max, x_max` in 0..1000, `box_2d_to_bbox([y_min, x_min, y_max, x_max])` SHALL return a dict with `x_min = x_min/1000`, `y_min = y_min/1000`, `x_max = x_max/1000`, `y_max = y_max/1000` (axes reordered, not mixed up), and every value SHALL lie in [0, 1]. *For any* input that is not a list or tuple of exactly four finite numbers (wrong length, NaN, ±inf, bool, string, None, nested values), the function SHALL return `None` and SHALL NOT raise.

**Validates: Requirements 7.2, 7.6, 7.7**

### Property 26: Bounding boxes stay within 0..1 for arbitrary box_2d input

*For any* FakeReader page whose rows carry arbitrary `box_2d` values (integers inside and outside 0..1000, floats, NaN, ±inf, bools, strings, wrong lengths, None), every Bounding_Box in the ReadResult SHALL have all coordinates in [0, 1] with `x_min <= x_max` and `y_min <= y_max`, and each row whose `box_2d` is malformed SHALL be the full page with one "line location unknown" warning.

**Validates: Requirements 7.1, 7.2, 7.3, 7.4, 7.5, 7.6, 7.7**

### Property 27: Model resolution precedence

*For any* explicit model argument, environment mapping and `GHOST_READER_MODEL` value (each possibly `None`, empty, whitespace-only or a name), `resolve_model` SHALL return the stripped explicit argument if it is non-blank, otherwise the stripped `GHOST_READER_MODEL` if it is non-blank, otherwise `DEFAULT_MODEL`; the result SHALL never be blank.

**Validates: Requirements 3.2**

## Error Handling

| Situation | Behaviour | Requirement |
| --- | --- | --- |
| Empty, oversize, non-image, or corrupt image | `ImageError` with a code and message listing JPEG, PNG, WebP or the 10 MB limit; reader not called; nothing saved | 4.2 to 4.4, 4.7 |
| Missing/blank `GEMINI_API_KEY` | `ConfigError` naming the variable, no client built; MCP startup still succeeds with a stderr warning | 3.4, 12.11, 12.12, 13.8 |
| Gemini timeout (60 s), rate limit, auth failure, network failure, busy (503), model unavailable (404) | `ReadError(kind=...)`, one attempt, no retry, no partial rows | 3.10, 10.6 |
| Model output is not JSON or fails Pydantic | `ReadError(kind="invalid_response")` with validation details | 3.9 |
| Unreadable cell, bad enum, bad date, bad money | Cell becomes unclear (`value=None`, `confidence="low"`, `raw_text` kept) | 2.7 to 2.9, 5.x, 6.x |
| Bad or missing `box_2d` (wrong length, NaN, inf, bool, string) | `box_2d_to_bbox` returns `None`; full-page box with a row warning | 7.6, 7.7 |
| Out-of-range or inverted `box_2d` values | Converted to out-of-range floats, then clamped and swapped by the sanitiser | 7.4, 7.5 |
| Blank `GHOST_READER_MODEL` | Falls back to the default model; not an error | 3.2 |
| Reader supplies a row status | Discarded; row is `proposed` | 8.3 |
| Written total unreadable | No arithmetic flag; one page warning | 9.6 |
| No rows on page | Empty row list and a "no rows were found" warning | 10.3 |
| More than 200 rows | `ReadError(kind="too_many_rows")`, never silently truncated | 10.2 |
| Decision on a decided row, or confirm with bad cells | `DecisionError` listing offending fields | 8.5, 8.6 |
| Schema YAML malformed, empty, oversize, or invalid | `SchemaValidation` with all errors (path, message, line when YAML syntax); no schema object | 1.7, 1.8, 1.11 |
| Bundled schema missing or invalid | Omitted from the list; error names the schema | 11.9 |
| Unexpected exception in an MCP tool | `ToolError(type, message)` with key redacted | 12.9 |

Principles:

- Fail closed. Anything that could produce a wrong number produces an unclear cell instead.
- Secrets. `redact()` replaces the key value in every message before it leaves the package. The key is never written to logs.
- No partial results. A pipeline error leaves the caller with an exception, not a half-built `ReadResult`.
- The MCP layer turns every exception into a `ToolError`, so the stdio session survives.

## Testing Strategy

Property-based testing applies here: the core is pure logic (parsers, normalisers, sanitisers, arithmetic, serialisers). The vision model, the MCP transport and packaging are external or structural, so they use example, mock, and smoke tests.

### Tooling

- Python 3.12+ (CI also runs 3.14), `pytest`, `hypothesis`. No homemade property testing.
- Hypothesis profile registered in `conftest.py`: `max_examples=100` minimum (higher locally allowed), `deadline=None`, and the whole property suite must finish within 120 seconds (Req 15.8). A failing property reports Hypothesis's shrunk minimal input (Req 15.9).
- Each correctness property is implemented by a single `@given` test, tagged with a comment in the form **Feature: ghost-reader, Property N: <title>**.

### Network guard

An autouse fixture in `conftest.py` replaces `socket.socket.connect` and `socket.create_connection` with a function that raises `AssertionError("network connection attempted: host:port")`. All tests use `FakeReader` or a fake Gemini client, so the suite runs with `GEMINI_API_KEY` unset and offline (Req 14.5, 14.6). One example test confirms the guard trips.

### Generators (`tests/strategies.py`)

- `digit_mixed(text)`: rewrites each ASCII digit into one of three digit sets.
- `money_text()`: rupee amount, digit mix, separators, markers, whitespace.
- `valid_dates()`: `st.dates(date(1900,1,1), date(2100,12,31))`.
- `register_schemas()`: valid schemas with Urdu and ASCII names, enum values, hints, and `total_of` when needed.
- `broken_schemas()`: valid schema plus a chosen set of injected errors, returning the expected error count.
- `raw_bboxes()`: dicts, lists, `None`, floats including NaN and inf, strings, short lists.
- `raw_box_2d()`: four integers in 0..1000, integers and floats outside that range, NaN, ±inf, bools, strings, wrong lengths, `None`.
- `model_env()`: explicit argument and `GHOST_READER_MODEL` value drawn from `None`, empty, whitespace, and names.
- `raw_cells()`, `raw_pages()` (0 to 100 rows, junk status and confidence values).
- `read_results()`: valid ReadResult trees.
- `non_image_bytes()`: random bytes, empty, truncated real images (built with Pillow in memory).

### Unit and example tests

- Schema: malformed YAML with known line numbers (Req 1.7); empty, over-100-KB and non-mapping documents (1.11); column and enum boundaries (1.2 to 1.4).
- Money: the six sample strings in Req 2.6; the 9,999,999,999 and 10,000,000,000 boundary (2.8).
- Image: one JPEG, PNG and WebP accepted; the exact 10,485,760-byte boundary; EXIF orientations 2 to 8 produce the expected upright pixels and 1, missing and 9 are unchanged (4.5, 4.6).
- GeminiReader with a fake client: prompt contains the "return null, do not guess" instruction (3.7); structured JSON is requested (3.8); each fake exception maps to its kind and the client is called once (3.10).
- `box_2d_to_bbox` conversion examples (Req 7):
  - `[100, 200, 300, 400]` gives `x_min=0.2, y_min=0.1, x_max=0.4, y_max=0.3` (input order is `[y_min, x_min, y_max, x_max]`; a swapped-axis implementation fails this test).
  - `[0, 0, 1000, 1000]` gives the full page `{0, 0, 1, 1}`.
  - Wrong length (3 or 5 items), `None`, a string, `[NaN, 0, 1, 1]`, `[0, inf, 1, 1]`, `[True, 0, 10, 10]`, `["1", "2", "3", "4"]` all give `None`.
  - `[-50, 0, 1200, 1000]` gives `y_min=-0.05, x_min=0.0, y_max=1.2, x_max=1.0`; after `sanitise_bbox` the box is `y_min=0, y_max=1` (clamped).
  - Inverted `[300, 400, 100, 200]` converts unchanged, and `sanitise_bbox` swaps the pairs.
  - Pipeline: a FakeReader row with `box_2d=[100,200,300,400]` yields that box; a row with only a 0..1 `bbox` still works; a row with malformed `box_2d` gets the full page and the warning even if `bbox` is also set.
- Gemini request: the prompt asks for `box_2d` as `[y_min, x_min, y_max, x_max]` on 0 to 1000, and the response schema has `box_2d` and no 0..1 `bbox`.
- Config: `resolve_model` examples (explicit wins over env; env wins over default; blank or whitespace env gives default); `GeminiReader().model` follows it.
- Source-literal check: a test reads every file under `src/ghost_reader/` and counts occurrences of the default model literal (`DEFAULT_MODEL`'s value, read from the constant, not retyped); it expects exactly one occurrence, located in `config.py`.
- Secrets: `.env.example`, `POWER.md` and `mcp.json` list `GHOST_READER_MODEL` by name only (no model name or key value in `mcp.json`; `.env.example` value empty).
- Pipeline: zero-row page gives the warning (10.3); missing total gives no flag and one warning (9.6); schema without money gives no flag and no warning (9.8).
- Bundled schemas: shape of `khata.yaml` and `milk_register.yaml`, zero validation errors, list returns 2 items with descriptions of at most 200 characters, a corrupted copy is omitted and named (11.1 to 11.9).
- MCP: `read_page` with a FakeReader injected through the reader factory returns confidence on every field (12.2); `list_schemas` and `validate_schema` outputs; the missing-key error (12.12); the server lists exactly three tools.
- Power: `POWER.md` has name, description of at most 300 characters, at least 3 keywords, a note that rows are `proposed`, one khata example, and names `GEMINI_API_KEY`; `mcp.json` starts `ghost-reader-mcp` over stdio and has no key value; `pyproject.toml` declares the console script (13.1 to 13.6).

### Smoke and static checks

- Static scan of every `.py` file for imports of the Revenant Ledger `app` package: zero matches (14.1).
- Scan the repo for any committed key-like value; `.env.example` has `GEMINI_API_KEY` with no value (3.12, 13.7).
- `pyproject.toml` has bounded versions for every runtime and test dependency (14.2).
- CI job: create a clean venv, `pip install ./ghost_reader[test]`, run `pytest --collect-only` (0 collection errors) and then the suite, with no Revenant Ledger package installed (14.3).
- Subprocess smoke test: launch `ghost-reader-mcp` with no key, confirm the stderr warning and a tool list within 5 seconds (12.11, 13.8). This is the only test that starts a process; it makes no network calls.

### Not covered by automated tests

Real handwriting accuracy of Gemini 2.5 Flash is not checked in CI, because it needs the network and a key. It is checked by hand with sample khata photos before release. The pipeline rules above hold no matter how good or bad the model output is, which is the point of the design.
