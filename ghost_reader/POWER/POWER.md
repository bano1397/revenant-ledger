---
name: "ghost-reader"
displayName: "Ghost Reader"
description: "Reads photos of handwritten ledger pages (khata, bahi khata, registers in Urdu, Roman Urdu or English) into proposed rows with per-field confidence. Nothing is saved without human review."
keywords:
  - ghost-reader
  - ledger
  - khata
  - handwriting
  - OCR
  - register
  - urdu
---

# Ghost Reader

## Overview

Ghost Reader turns a photo of a handwritten register page into structured rows. You describe the page with a register schema (a YAML file listing the columns), and the server returns one row per written line. Each cell carries a `confidence` of `high`, `medium` or `low`, and each row carries a `bbox` showing where the line sits on the page.

Money is returned as integer paisa, never as a float. Dates are ISO 8601 (`YYYY-MM-DD`), and Urdu numerals and month names are converted for you.

Two schemas ship with the package: `khata` (date, customer, item, amount, type) and `milk_register` (date, customer, litres, amount).

## Installation

Install the package so that the `ghost-reader-mcp` command is on your PATH:

```
pip install ./ghost_reader
```

Run this from the repository root. Python 3.12 or newer is required. The server talks to the editor over stdio.

## Configuration

| Variable | Required | Purpose |
| --- | --- | --- |
| `GEMINI_API_KEY` | Yes | Your Google Gemini API key. Set it in your environment. Never commit it. |
| `GHOST_READER_MODEL` | No | Overrides the Gemini model. Blank or unset means the package default, `gemini-3.8-flash`. |

`mcp.json` only holds the placeholders `${GEMINI_API_KEY}` and `${GHOST_READER_MODEL}`. If the key is missing, the server still starts and writes a warning to stderr, and `read_page` returns a `config_error`.

## Tools

Arguments are flat: each field is a top-level argument of the tool, with no wrapper object.

### read_page

Reads one page image into proposed rows.

```json
{"image_path": "/path/to/page.jpg", "schema_name": "khata"}
```

| Field | Type | Notes |
| --- | --- | --- |
| `image_path` | string | Path to a JPEG, PNG or WebP file (max 10 MB). |
| `image_base64` | string | Base64 image data (max 10 MB decoded). |
| `schema_name` | string | A bundled schema name, such as `khata`. |
| `schema_yaml` | string | An inline register schema (max 100 KB). |
| `year` | integer, optional | Used for dates written without a year. Otherwise such dates are marked unclear. |

Give exactly one of `image_path` or `image_base64`, and exactly one of `schema_name` or `schema_yaml`. The output holds either `result` or `error` (`{type, message}`).

Model-call failures come back as these error types: `timeout`, `rate_limit`, `authentication`, `network`, `busy` (Gemini HTTP 503, try again shortly), `model_unavailable` (Gemini HTTP 404, the model name is not available), `invalid_response` and `too_many_rows`.

Other error types:

- `invalid_input`: the arguments are wrong (both or neither image source, an unknown schema, a bad path or bad base64).
- `invalid_image`: the image is empty, too large, not JPEG, PNG or WebP, or cannot be decoded. The message starts with the reason code, for example `unsupported_format`.
- `config_error`: `GEMINI_API_KEY` is missing.
- `internal_error`: an unexpected failure inside the server. The message starts with the exception name.

No message ever holds the API key.

### list_schemas

Lists the bundled schemas. It takes no arguments (`{}`); the output is `{"schemas": [{"name", "description"}], "errors": []}`.

### validate_schema

Checks a register schema before you use it.

```json
{"schema_yaml": "name: my_register\ncolumns: ..."}
```

The output is `{"valid": bool, "errors": [{"path", "message"}]}`. All errors are reported at once.

## Review rules

- Every row comes back with `status: "proposed"`. A person must explicitly confirm each row before it is saved. Nothing is saved silently.
- A field that cannot be read is `null` with `unclear: true` and `confidence: "low"`. The server never guesses a value.
- When a schema has a money column and the page has a written total, the `arithmetic` result compares the sum of the read amounts with that total. Unclear amounts are left out of the sum and counted in `excluded_row_count`. A mismatch is a flag for review. Rows are never changed.

## Limitations

Urdu-script accuracy is weaker than Roman Urdu or English. In day-1 testing, Urdu-script amounts were read correctly 57% of the time, against 100% for Roman Urdu and English. Review every unclear and low-confidence cell, use the arithmetic check, and consider trying another model with `GHOST_READER_MODEL`. This figure comes from manual testing, not from the automated suite.

## Privacy

The page image is sent only to the Gemini API for reading. It is not sent anywhere else, and the server does no analytics.

## Example: reading a khata page

Input: a photo of a khata page and the bundled `khata` schema.

```json
{"image_path": "/home/user/pages/khata_page_1.jpg", "schema_name": "khata", "year": 2024}
```

Result (shortened to two rows, with the second line partly unreadable):

```json
{
  "result": {
    "schema_name": "khata",
    "model": "<model used>",
    "rows": [
      {
        "line_number": 1,
        "cells": {
          "date": {"value": "2024-11-05", "confidence": "high", "unclear": false, "raw_text": "۵ نومبر"},
          "customer": {"value": "علی", "confidence": "high", "unclear": false, "raw_text": "علی"},
          "item": {"value": "چینی", "confidence": "medium", "unclear": false, "raw_text": "چینی"},
          "amount": {"value": 125000, "confidence": "medium", "unclear": false, "raw_text": "۱۲۵۰ روپے"},
          "type": {"value": "udhaar", "confidence": "high", "unclear": false, "raw_text": "udhaar"}
        },
        "bbox": {"x_min": 0.05, "y_min": 0.10, "x_max": 0.95, "y_max": 0.16},
        "status": "proposed",
        "warnings": []
      },
      {
        "line_number": 2,
        "cells": {
          "date": {"value": "2024-11-06", "confidence": "high", "unclear": false, "raw_text": "۶ نومبر"},
          "customer": {"value": "علی", "confidence": "high", "unclear": false, "raw_text": "علی"},
          "item": {"value": null, "confidence": "low", "unclear": true, "raw_text": null},
          "amount": {"value": 50000, "confidence": "low", "unclear": false, "raw_text": "۵۰۰ روپے"},
          "type": {"value": "jama", "confidence": "high", "unclear": false, "raw_text": "jama"}
        },
        "bbox": {"x_min": 0.05, "y_min": 0.17, "x_max": 0.95, "y_max": 0.23},
        "status": "proposed",
        "warnings": []
      }
    ],
    "arithmetic": {
      "mismatch": false,
      "computed_total_paisa": 175000,
      "written_total_paisa": 175000,
      "difference_paisa": 0,
      "excluded_row_count": 0
    },
    "warnings": []
  }
}
```

Both rows are `proposed`. The user should check row 2, where the item is unclear and the amount has low confidence, before confirming anything. The totals agree here (125000 + 50000 = 175000 paisa), but the check only compares sums, so a matching total does not replace the review.
