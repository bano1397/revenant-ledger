# Implementation Plan: Ghost Reader

## Overview

Ghost Reader is built in Python 3.12+ as a standalone package under `ghost_reader/` (own `pyproject.toml`, source in `ghost_reader/src/ghost_reader/`, tests in `ghost_reader/tests/`). The order is bottom-up: scaffold and config first, then the pure modules (digits, money, dates, schema, models, boxes, cells, arithmetic), then the pipeline, readers, decisions, bundled schemas, MCP server and Kiro Power packaging. Each step is wired into the next, so no code is left orphaned. The package must never import from the Revenant Ledger `app` package.

## Tasks

- [x] 1. Scaffold the package and configuration
  - [x] 1.1 Create package skeleton, config, errors and test harness
    - Create `ghost_reader/pyproject.toml` with `requires-python >=3.12`, bounded runtime deps (`pydantic`, `pyyaml`, `pillow`, `google-genai`, `mcp`), test extras (`pytest`, `hypothesis`), package data for `schemas/*.yaml`
    - Create `src/ghost_reader/__init__.py`, `errors.py` (GhostReaderError, ConfigError, ImageError, ReadError, DecisionError, SchemaValidationError)
    - Create `config.py` with `DEFAULT_MODEL` (the only place the model literal appears in `src/`), `MODEL_ENV_VAR`, and `resolve_model(explicit, env)` (explicit > `GHOST_READER_MODEL` > default; blank values skipped; result stripped)
    - Create `tests/conftest.py` with the Hypothesis profile (`max_examples>=100`, `deadline=None`) and an autouse network guard that makes `socket.socket.connect` and `socket.create_connection` raise an error naming the attempted host and port
    - Create `tests/strategies.py` with shared generators (`digit_mixed`, `valid_dates`, `model_env`) to be extended by later tasks
    - Update the repo `.env.example` to list `GEMINI_API_KEY=` and `GHOST_READER_MODEL=` with no values and a comment that blank means the package default
    - _Requirements: 3.2, 3.12, 3.13, 3.14, 13.7, 14.2, 14.5, 14.6, 15.8_

  - [x] 1.2 Write model-resolution tests and the single-literal test
    - **Property 27: Model resolution precedence**
    - **Validates: Requirements 3.2, 3.13, 15.13**
    - Hypothesis test over explicit argument and `GHOST_READER_MODEL` each drawn from `None`, empty, whitespace, or a name; result is never blank
    - Unit examples: explicit wins over env; env wins over default; blank or whitespace env gives default
    - Single-literal test: read every file under `src/ghost_reader/`, count occurrences of the value of `DEFAULT_MODEL` (read from the constant, not retyped); expect exactly one, in `config.py`
    - Test that the network guard trips on an attempted connection
    - _Requirements: 3.13, 3.14, 14.6, 15.13, 15.14_

- [x] 2. Implement digit normalisation and money parsing
  - [x] 2.1 Implement `digits.py` (Digit_Normaliser)
    - `normalise_digits(text)` using one `str.maketrans` table mapping U+0660 to U+0669 and U+06F0 to U+06F9 to ASCII; length-preserving, all other characters unchanged
    - _Requirements: 2.4, 6.1_

  - [x] 2.2 Write property test for the Digit_Normaliser
    - **Property 4: Digit_Normaliser is digit-wise and leaves other characters alone**
    - **Validates: Requirements 2.4, 6.1**

  - [x] 2.3 Implement `money.py` (Money_Text_Parser)
    - `MoneyParse` model and `parse_money_text(text)`: normalise digits, strip Currency_Markers (`Rs`, `Rs.` case-insensitive, `روپے`, `/-`) and whitespace, strip `,` and `،`, require ASCII digits only, then `int(digits) * 100`; no floats anywhere
    - Return `paisa=None` with `raw_text` kept for empty, non-digit, negative, decimal, or over 999,999,999,999 paisa input
    - _Requirements: 2.1, 2.4, 2.5, 2.6, 2.7, 2.8, 2.9_

  - [x] 2.4 Write property test for money text conversion
    - **Property 2: Money text converts to exact integer paisa**
    - **Validates: Requirements 2.1, 2.4, 2.5, 2.6, 15.10**
    - Add the six sample strings from Requirement 2.6 and the 9,999,999,999 / 10,000,000,000 boundary as unit tests

  - [x] 2.5 Write property test for unparseable money
    - **Property 3: Unparseable or out-of-range money is unclear and never guessed**
    - **Validates: Requirements 2.7, 2.8, 2.9**

- [x] 3. Implement date parsing
  - [x] 3.1 Implement `dates.py` (Date_Parser and formatter)
    - `parse_date_text(text, default_year)` returning `DateParse(iso, raw_text)`; uses `normalise_digits`; accepts ISO `YYYY-MM-DD`, day-first numeric `D/M/Y` and `D/M`, and day plus month name in either order
    - Month tables for Urdu script (including `نومبر`), Roman Urdu, and English (full and three-letter, case-insensitive); unknown month, two-digit year, missing year without `default_year`, and invalid calendar dates all give unclear; never raises
    - `format_iso(d)` writes `YYYY-MM-DD` with a four-digit year
    - _Requirements: 6.1, 6.2, 6.3, 6.4, 6.5, 6.6, 6.7, 6.8, 6.9_

  - [x] 3.2 Write property test for date round-trip and digit sets
    - **Property 5: Date format and parse round-trip, independent of digit set**
    - **Validates: Requirements 6.1, 6.4, 6.9, 6.10, 15.6**

  - [x] 3.3 Write property tests for month names, year handling and invalid dates
    - **Property 6: Month names map to the right month**
    - **Property 7: Year handling and invalid dates never invent a value**
    - **Validates: Requirements 6.2, 6.3, 6.5, 6.6, 6.7, 6.8**

- [x] 4. Implement the Register_Schema and validator
  - [x] 4.1 Implement `schema.py`
    - `ColumnType`, `LanguageHint`, `Column` (enum values 1 to 100 unique, `StrictInt` `default`/`example` for money), `RegisterSchema` (1 to 50 columns, unique names case-sensitive, 0 to 3 unique hints, `total_of` rules for more than one money column)
    - `validate_schema_yaml(text)` returning `SchemaValidation(schema_, errors)`: empty / over 100 KB / non-mapping checks, `yaml.safe_load` with 1-based line number from `MarkedYAMLError`, all Pydantic errors collected with field paths, no schema object when any error exists
    - `dump_schema_yaml(schema)` using `yaml.safe_dump(allow_unicode=True, sort_keys=False)`
    - _Requirements: 1.1, 1.2, 1.3, 1.4, 1.5, 1.6, 1.7, 1.8, 1.10, 1.11, 2.3, 9.9_

  - [x] 4.2 Write property test for schema round-trip
    - **Property 16: Register_Schema serialise and parse round-trip**
    - **Validates: Requirements 1.1, 1.9, 1.10, 15.5**
    - Extend `tests/strategies.py` with `register_schemas()` including Urdu-script names and enum values

  - [x] 4.3 Write property test for invalid schemas
    - **Property 15: Invalid schemas are rejected with every error and no object**
    - **Validates: Requirements 1.5, 1.6, 1.8, 9.9**
    - Extend `tests/strategies.py` with `broken_schemas()` returning the expected error count

  - [x] 4.4 Write unit tests for the schema validator
    - Malformed YAML with a known line number; empty, over-100-KB and non-mapping documents; column count, name length and enum size boundaries; hint limits
    - _Requirements: 1.2, 1.3, 1.4, 1.7, 1.11_

- [x] 5. Checkpoint - Ensure all tests pass
  - Ensure all tests pass, ask the user if questions arise.

- [x] 6. Implement models, boxes, cells and arithmetic
  - [x] 6.1 Implement `models.py`
    - Frozen Pydantic models: `BBox` (0 to 1, no inf/nan, min <= max), `Cell` (`unclear == (value is None)`, unclear implies `low`), `ProposedRow`, `ArithmeticFlag`, `ReadResult` (including optional `model`, row limit 200, warning limits, line numbers 1..n); `PaisaInt` as `StrictInt` in range
    - Add `validate_cell_for_column(cell, column)`
    - _Requirements: 2.1, 2.2, 5.1, 5.2, 7.1, 7.2, 7.3, 10.1, 10.2, 10.4, 10.5, 3.15_

  - [x] 6.2 Write property test for ReadResult JSON round-trip
    - **Property 17: ReadResult JSON round-trip**
    - **Validates: Requirements 10.4, 15.7**
    - Extend `tests/strategies.py` with `read_results()` including `model` as `None` and as a name

  - [x] 6.3 Write property test for float rejection in money values
    - **Property 1: Money columns reject every float**
    - **Validates: Requirements 2.2, 2.3, 15.1**
    - Cover Money_Column cell values in `Cell`/`ReadResult`, and `default`/`example` in the schema validator; error names the column

  - [x] 6.4 Implement `boxes.py`
    - `box_2d_to_bbox(box_2d)`: accept only a list/tuple of exactly four finite non-bool numbers `[y_min, x_min, y_max, x_max]`, divide by 1000 and reorder to x_min, y_min, x_max, y_max; otherwise return `None`; never raises; no range clamping here
    - `sanitise_bbox(raw)` returning `(BBox, location_known)`: accept mapping or four-number list; non-finite, non-numeric or short input gives the full page and `location_known=False`; clamp to [0, 1] then swap inverted pairs
    - _Requirements: 7.2, 7.3, 7.4, 7.5, 7.6, 7.7, 7.9, 7.10, 7.11_

  - [x] 6.5 Write box_2d conversion unit tests and property test
    - **Property 25: box_2d converts to the correct 0..1 box**
    - **Validates: Requirements 7.2, 7.6, 7.7, 7.9, 7.10, 7.11, 15.11, 15.12**
    - `[100, 200, 300, 400]` gives x_min 0.2, y_min 0.1, x_max 0.4, y_max 0.3; `[0, 0, 1000, 1000]` gives the full page; wrong length, `None`, string, NaN, infinity and boolean inputs give `None`; `[-50, 0, 1200, 1000]` converts to out-of-range floats that `sanitise_bbox` clamps; inverted input is swapped by `sanitise_bbox`
    - Add `raw_box_2d()` to `tests/strategies.py`

  - [x] 6.6 Write property test for bounding box sanitising
    - **Property 9: Bounding boxes are always valid**
    - **Validates: Requirements 7.1, 7.2, 7.3, 7.4, 7.5, 7.6, 7.7, 15.2**
    - Add `raw_bboxes()` to `tests/strategies.py`

  - [x] 6.7 Implement `cells.py`
    - `normalise_cell(raw, column, default_year)`: missing reading or null text gives unclear/low; money via `parse_money_text`, date via `parse_date_text`, enum by exact membership, text passthrough (blank counts as no reading); confidence kept only if exactly `high`/`medium`/`low`, else `low`; unclear cells always `low` with `raw_text` set to the exact reader text or `None`; never fill defaults
    - _Requirements: 2.7, 2.8, 2.9, 5.1, 5.2, 5.3, 5.4, 5.5, 5.6, 5.7, 5.8_

  - [x] 6.8 Write property test for cell normalisation
    - **Property 8: Cell normalisation always yields a consistent Cell**
    - **Validates: Requirements 5.1, 5.2, 5.3, 5.4, 5.5, 5.6, 5.7, 5.8**
    - Add `raw_cells()` to `tests/strategies.py`

  - [x] 6.9 Implement `arithmetic.py`
    - `compare_totals(amounts, written_total, excluded)` with integer-only arithmetic; `check_total(rows, schema, written_total)` choosing the total column from `total_of` or the sole money column, excluding unclear cells and counting them, returning `(None, [])` with no money column and `(None, ["page total was not read"])` when the total is unclear; never modifies rows
    - _Requirements: 9.1, 9.2, 9.3, 9.4, 9.5, 9.6, 9.7, 9.8, 9.10_

  - [x] 6.10 Write property test for the mismatch rule
    - **Property 12: Arithmetic mismatch if and only if sum differs from written total**
    - **Validates: Requirements 9.1, 9.2, 9.3, 9.4, 9.5, 15.3**

  - [x] 6.11 Write property test for exclusion and row immutability
    - **Property 13: Unclear amounts are excluded and counted, and rows are never changed**
    - **Validates: Requirements 9.1, 9.7, 9.10**

- [x] 7. Checkpoint - Ensure all tests pass
  - Ensure all tests pass, ask the user if questions arise.

- [x] 8. Implement image handling, reader interface, fake reader and pipeline
  - [x] 8.1 Implement `images.py`
    - `prepare_image(data)`: empty, over 10,485,760 bytes, unsupported format (by content via Pillow), or undecodable data raises `ImageError` with the matching code and message (lists JPEG, PNG, WebP; 10 MB limit; retake the photo); JPEG with EXIF orientation 2 to 8 is transposed upright and re-encoded, otherwise bytes are returned unchanged
    - _Requirements: 4.1, 4.2, 4.3, 4.4, 4.5, 4.6, 4.7_

  - [x] 8.2 Write property test and unit tests for image handling
    - **Property 18: Non-image input is rejected before the reader is called**
    - **Validates: Requirements 4.2, 4.3, 4.4, 4.7**
    - Add `non_image_bytes()` to `tests/strategies.py`; unit tests for JPEG/PNG/WebP acceptance, the exact 10,485,760-byte boundary, EXIF orientations 2 to 8 versus 1, missing and 9
    - _Requirements: 4.1, 4.5, 4.6_

  - [x] 8.3 Implement `readers/base.py` and `readers/fake.py`
    - `RawCell`, `RawRow` (loose `box_2d`, `bbox`, `status` as `Any`), `RawPage`, `PageReader` protocol
    - `FakeReader(page, error)` with a `calls` counter and optional `model` attribute; no network
    - Add `raw_pages()` to `tests/strategies.py`
    - _Requirements: 3.1, 3.5, 8.3_

  - [x] 8.4 Implement `pipeline.py`
    - `read_page(image, schema, reader, year)`: `prepare_image`, `reader.read`, normalise each schema column per row (missing column is unclear), convert `box_2d` via `box_2d_to_bbox` when present (else use `bbox`), sanitise, add one "line location unknown" warning when needed, discard any supplied `status`, stable sort by `bbox.y_min`, assign line numbers from 1, set `status="proposed"`, run `check_total`
    - Zero rows adds the "no rows were found" warning; more than 200 rows raises `ReadError(kind="too_many_rows")`; cap warnings at 50 with 300 characters each; record `reader.model` in `ReadResult.model`; propagate reader errors with no partial result
    - Export `read_page` and key models from `__init__.py`
    - _Requirements: 3.15, 5.x, 7.1, 7.6, 7.8, 8.1, 8.2, 8.3, 8.7, 9.6, 10.1, 10.2, 10.3, 10.5, 10.6_

  - [x] 8.5 Write property tests for ordering and box ranges through the pipeline
    - **Property 10: Rows are ordered by sanitised y_min and numbered from 1**
    - **Property 26: Bounding boxes stay within 0..1 for arbitrary box_2d input**
    - **Validates: Requirements 7.1, 7.2, 7.3, 7.4, 7.5, 7.6, 7.7, 7.8, 10.5**

  - [x] 8.6 Write property tests for proposed-only rows and reader failures
    - **Property 11: A page read only produces proposed rows** (pipeline part)
    - **Property 19: Reader failures never yield a partial result**
    - **Validates: Requirements 3.9, 8.1, 8.2, 8.3, 10.6, 15.4**

  - [x] 8.7 Write pipeline unit tests
    - Zero-row page warning; missing written total gives no flag and one warning; schema without money gives no flag and no warning; `box_2d=[100,200,300,400]` yields that box; row with only a 0..1 `bbox` still works; malformed `box_2d` gives the full page and warning even when `bbox` is set; more than 200 rows raises
    - _Requirements: 7.6, 7.9, 9.6, 9.8, 10.2, 10.3_

- [x] 9. Implement the human decision API
  - [x] 9.1 Implement `decisions.py`
    - `decide(row, decision, schema, cells)`: reject unless status is `proposed` (`DecisionError`); `reject` returns a copy with status `rejected`; `confirm` re-validates supplied cells against column types and raises listing every unclear, missing or invalid field; returns new rows only, never mutates input; no I/O
    - _Requirements: 8.4, 8.5, 8.6, 8.7_

  - [x] 9.2 Write property test for decisions
    - **Property 14: Human decisions follow the proposed-only state machine**
    - **Validates: Requirements 8.4, 8.5, 8.6**

- [x] 10. Implement the Gemini reader
  - [x] 10.1 Implement `readers/gemini.py`
    - `GeminiReader(api_key, model, timeout_s=60, client_factory)`; model from `resolve_model`; key from `GEMINI_API_KEY`, blank or missing raises `ConfigError` naming the variable before any client is built
    - `build_prompt(schema)` includes column names, types, enum values, language hints, the "null if unreadable, do not guess" instruction, the `box_2d` native format `[y_min, x_min, y_max, x_max]` on 0 to 1000, and the confidence levels
    - Request JSON output with a response schema declaring `box_2d` (not a 0..1 `bbox`); validate with `RawPage.model_validate_json`; invalid output raises `ReadError(kind="invalid_response")`; one attempt, 60 s timeout, errors mapped to `timeout`, `rate_limit`, `authentication` or `network`
    - `redact(text, key)` applied to every error message; import `google-genai` lazily
    - _Requirements: 3.2, 3.3, 3.4, 3.6, 3.7, 3.8, 3.9, 3.10, 3.11_

  - [x] 10.2 Write property tests for key handling and prompt content
    - **Property 21: Blank API key fails fast with no network**
    - **Property 22: Errors never contain the API key**
    - **Property 23: Prompt carries the whole schema**
    - **Validates: Requirements 3.3, 3.4, 3.6, 12.9, 12.12**

  - [x] 10.3 Write GeminiReader unit tests with a fake client
    - Prompt contains the no-guess instruction and the `box_2d` format; structured JSON requested with `box_2d` in the response schema; each fake exception maps to its kind with exactly one client call; `GeminiReader().model` follows `resolve_model`
    - _Requirements: 3.2, 3.6, 3.7, 3.8, 3.10_

  - Note: the page-review change (`.kiro/specs/page-review`, task 1) later added two classifier kinds, HTTP 503 as `busy` and HTTP 404 as `model_unavailable` (Req 3.10). The checkboxes above are unchanged.

- [x] 11. Add bundled schemas
  - [x] 11.1 Create bundled YAML files and `bundled.py`
    - `schemas/khata.yaml`: date (date), customer (text), item (text), amount (integer_money), type (enum `udhaar`, `jama`); hints `urdu`, `roman_urdu`, `english`; description of at most 200 characters
    - `schemas/milk_register.yaml`: date (date), customer (text), litres (text), amount (integer_money); same hints
    - `list_bundled_schemas()` returns valid items plus errors naming any missing or invalid file; `load_bundled_schema(name)` via `importlib.resources`
    - _Requirements: 11.1, 11.2, 11.3, 11.4, 11.5, 11.6, 11.7, 11.8, 11.9_

  - [x] 11.2 Write bundled schema tests
    - Shape of both schemas, zero validation errors, list returns two items with descriptions of at most 200 characters, a corrupted copy is omitted and named while the other is still returned
    - _Requirements: 11.1 to 11.9_

- [x] 12. Checkpoint - Ensure all tests pass
  - Ensure all tests pass, ask the user if questions arise.

- [x] 13. Implement the MCP server
  - [x] 13.1 Implement `mcp_server.py`
    - `FastMCP("ghost-reader-mcp")` over stdio with exactly three tools: `read_page`, `list_schemas`, `validate_schema`; Pydantic input and output models for each (`ReadPageInput/Output`, `ListSchemasOutput`, `ValidateSchemaInput/Output`, `ToolError`)
    - `read_page` checks in order: exactly one image source and one schema source, resolve schema (bundled name or inline YAML), resolve image (path or base64 up to 10 MB decoded), then build the reader through an injectable factory, so all invalid input returns an error before any reader exists; missing key returns an error without a key value
    - Wrapper turns unexpected exceptions into `ToolError(type, message)` with key redacted
    - `main()` writes a stderr warning naming `GEMINI_API_KEY` when unset but still starts; stdout stays clean
    - _Requirements: 12.1 to 12.12, 13.8_

  - [x] 13.2 Write property tests for MCP tools
    - **Property 20: Invalid MCP read_page input never reaches the reader**
    - **Property 24: validate_schema reports valid exactly when there are no errors**
    - **Property 11: A page read only produces proposed rows** (MCP `read_page` part)
    - **Validates: Requirements 12.4, 12.6, 12.7, 12.8, 12.10**

  - [x] 13.3 Write MCP unit and smoke tests
    - `read_page` with an injected FakeReader returns confidence on every field; `list_schemas` output; missing-key error; exactly three tools listed
    - Subprocess smoke test: launch `ghost-reader-mcp` with no key, confirm the stderr warning and a tool list within 5 seconds
    - _Requirements: 12.1, 12.2, 12.3, 12.11, 12.12, 13.8_

- [x] 14. Package the Kiro Power
  - [x] 14.1 Create `POWER/POWER.md`, `POWER/mcp.json` and the console script
    - `POWER.md`: name, description of at most 300 characters, at least 3 keywords, usage for each of the three tools, a statement that every row is `proposed` and needs human confirmation, `GEMINI_API_KEY` as required and `GHOST_READER_MODEL` as optional, exactly one worked khata example with `confidence` per field
    - `mcp.json`: start `ghost-reader-mcp` over stdio with `env` placeholders `${GEMINI_API_KEY}` and `${GHOST_READER_MODEL}` only
    - Add `[project.scripts] ghost-reader-mcp = "ghost_reader.mcp_server:main"` to `pyproject.toml`
    - _Requirements: 13.1, 13.2, 13.3, 13.4, 13.5, 13.6_

  - [x] 14.2 Write Power packaging tests
    - `POWER.md` fields and limits, one khata example, proposed-only statement; `mcp.json` command and placeholders with no values; console script entry present; `.env.example` lists both names with no values
    - _Requirements: 3.12, 13.1 to 13.7_

  - [x] 14.3 Write static and independence checks
    - Scan every `.py` file for imports from the Revenant Ledger `app` package (expect zero); scan the repo for key-like values; assert bounded versions for every dependency in `pyproject.toml`; assert the suite makes no outbound connections with `GEMINI_API_KEY` unset
    - _Requirements: 13.7, 14.1, 14.2, 14.4, 14.5_

- [x] 15. Final checkpoint - Ensure all tests pass
  - Ensure all tests pass, ask the user if questions arise.

- [x] 16. Map written entry-type words to udhaar / jama
  - [x] 16.1 Add enum aliases to the schema, the cell normaliser, the prompt and khata.yaml
    - `schema.py`: optional `aliases` on enum columns (keys must be allowed values; each alias 1 to 64 chars; no alias repeated across values after casefold+strip; an alias may not equal a different value); `aliases` on a non-enum column is an error; YAML round-trip keeps aliases
    - `cells.py`: an enum text that, after strip + casefold, equals an allowed value or one of its aliases maps to that value, keeps the reader's confidence, and keeps the text as written in `raw_text`; any other text stays unclear/null/`low`
    - `readers/gemini.py` `build_prompt`: include the schema description and, per enum value, its accepted written words; still ask for text exactly as written
    - `schemas/khata.yaml`: udhaar: udhaar, udhar, baqi, baaki, qarz, credit, due, ادھار; jama: jama, wusool, wasool, mila, ada, paid, payment, received, cash, جمع. "diya" is not listed
    - Keep the existing static tests green (the single model-literal test, the khata schema tests, description length limits); update tests that assert exact khata.yaml contents or exact prompt text
    - Tests: "credit", " Credit ", "PAID", "wusool", "ادھار" map correctly; "diya", "gift" and "" stay unclear/low; raw_text keeps the written text; confidence kept; schema validation errors for a duplicate alias, an alias key that is not a value, and aliases on a text column; the prompt contains the description and the alias words; a Hypothesis property that any alias with random case and surrounding whitespace maps to its value
    - Check the Backend still passes (`backend/tests`), because it uses the khata schema; Backend row views must show `raw_text` for mapped cells without breaking existing tests
    - _Requirements: 1.12, 1.13, 3.16, 5.9, 11.10, 11.11_

## Notes

- All tasks, including test tasks, are required
- Each task references specific requirements for traceability
- Checkpoints ensure incremental validation
- Property tests validate universal correctness properties (Hypothesis, at least 100 examples each)
- Unit tests validate specific examples and edge cases
- Real Gemini accuracy (including the Urdu-script amount weakness) is checked by hand, not in CI

## Task Dependency Graph

```json
{
  "waves": [
    { "id": 0, "tasks": ["1.1"] },
    { "id": 1, "tasks": ["1.2", "2.1", "4.1", "6.1", "6.4", "8.1"] },
    { "id": 2, "tasks": ["2.2", "2.3", "3.1", "4.2", "4.3", "4.4", "6.2", "6.5", "6.6", "8.2", "8.3"] },
    { "id": 3, "tasks": ["2.4", "3.2", "6.3", "6.7", "6.9", "11.1"] },
    { "id": 4, "tasks": ["2.5", "3.3", "6.8", "6.10", "6.11", "8.4", "9.1", "10.1", "11.2"] },
    { "id": 5, "tasks": ["8.5", "8.6", "8.7", "9.2", "10.2", "10.3", "13.1"] },
    { "id": 6, "tasks": ["13.2", "13.3", "14.1"] },
    { "id": 7, "tasks": ["14.2", "14.3"] },
    { "id": 8, "tasks": ["16.1"] }
  ]
}
```
