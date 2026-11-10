"""Live Gemini check: reads one real test page and prints the result or the real error.

Run from the repo root:  ghost_reader/.venv/bin/python tools/live_check.py
Needs GEMINI_API_KEY in the environment. The key is never printed.
"""

import sys
from pathlib import Path

from ghost_reader import load_bundled_schema, read_page
from ghost_reader.errors import ReadError
from ghost_reader.readers.gemini import GeminiReader

ROOT = Path(__file__).resolve().parents[1]
image = (ROOT / "test_data" / (sys.argv[1] if len(sys.argv) > 1 else "page3_english.png")).read_bytes()
schema = load_bundled_schema("khata")

try:
    result = read_page(image, schema, GeminiReader())
except ReadError as e:
    print("FAILED:", e)
    print("DETAILS:", getattr(e, "details", None))
    sys.exit(1)

print("OK, model:", result.model, "| rows:", len(result.rows))
for row in result.rows[:5]:
    print(" ", row)
