"""Day-1 feasibility test: can Gemini vision read khata pages accurately?

Sends each test page to Gemini, asks for structured JSON, and scores the result
against test_data/ground_truth.json.

Usage:
    python3 tools/day1_ocr_test.py
The script asks for your Gemini API key (input is hidden) unless GEMINI_API_KEY is set.
"""

import base64
import getpass
import json
import os
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "test_data"
MODEL = os.environ.get("GEMINI_MODEL", "gemini-3.8-flash")

PROMPT = """You are reading one page of a handwritten shop ledger (khata) from Pakistan.
It may be in Urdu (Nastaliq, right-to-left, Urdu digits), Roman Urdu or English.
Return ONLY JSON: {"rows": [{"date": str|null, "customer": str|null, "item": str|null,
"amount": int|null, "type": "udhaar"|"jama"|null, "confidence": "high"|"medium"|"low"}]}
Rules: convert Urdu digits to Western digits in "amount"; keep names in the original script;
"udhaar" = credit given (ادھار, udhaar, credit), "jama" = payment received (جمع, واپس, wapis, jama, paid);
if an amount is struck through and rewritten, use the new amount; if something is unreadable,
use null and confidence "low". Never guess."""

URDU_DIGITS = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")


def to_int(value):
    if value is None:
        return None
    digits = "".join(ch for ch in str(value).translate(URDU_DIGITS) if ch.isdigit())
    return int(digits) if digits else None


def normalise_type(value):
    v = (value or "").strip().lower()
    if v in {"udhaar", "udhar", "credit", "ادھار"}:
        return "udhaar"
    if v in {"jama", "paid", "جمع", "wapis"}:
        return "jama"
    return v or None


def ask_gemini(image_path, api_key):
    body = {
        "contents": [{"parts": [
            {"text": PROMPT},
            {"inline_data": {"mime_type": "image/png",
                             "data": base64.b64encode(image_path.read_bytes()).decode()}},
        ]}],
        "generationConfig": {"response_mime_type": "application/json", "temperature": 0},
    }
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{MODEL}:generateContent"
    req = urllib.request.Request(url, data=json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json", "x-goog-api-key": api_key})
    for attempt in range(4):  # Gemini sometimes returns 503 when busy
        try:
            with urllib.request.urlopen(req, timeout=120) as resp:
                data = json.load(resp)
            break
        except Exception as exc:
            if attempt == 3 or getattr(exc, "code", 500) < 500:  # only retry server errors
                raise
            wait = 5 * (attempt + 1)
            print(f"  busy ({exc}), retrying in {wait}s ...", flush=True)
            time.sleep(wait)
    text = data["candidates"][0]["content"]["parts"][0]["text"]
    return json.loads(text)["rows"]


def score(expected, got):
    """Per-row accuracy on amount and type, plus customer-name exact match."""
    n = len(expected)
    amount_ok = type_ok = name_ok = 0
    for i, exp in enumerate(expected):
        row = got[i] if i < len(got) else {}
        amount_ok += to_int(row.get("amount")) == to_int(exp["amount"])
        type_ok += normalise_type(row.get("type")) == normalise_type(exp["type"])
        name_ok += (row.get("customer") or "").strip() == exp["customer"].strip()
    return {"rows_expected": n, "rows_returned": len(got),
            "amount_accuracy": round(amount_ok / n, 2),
            "type_accuracy": round(type_ok / n, 2),
            "name_accuracy": round(name_ok / n, 2)}


def main():
    api_key = os.environ.get("GEMINI_API_KEY") or getpass.getpass("Gemini API key (hidden): ").strip()
    if not api_key:
        sys.exit("No API key given.")
    if "--list-models" in sys.argv:
        req = urllib.request.Request("https://generativelanguage.googleapis.com/v1beta/models?pageSize=200",
                                     headers={"x-goog-api-key": api_key})
        with urllib.request.urlopen(req, timeout=60) as resp:
            for m in json.load(resp).get("models", []):
                if "generateContent" in m.get("supportedGenerationMethods", []):
                    print(m["name"].removeprefix("models/"))
        return
    truth = json.loads((DATA / "ground_truth.json").read_text())
    results = {}
    for page, info in truth.items():
        image = DATA / f"{page}.png"
        print(f"Reading {image.name} ...", flush=True)
        try:
            rows = ask_gemini(image, api_key)
        except Exception as exc:  # report and continue with the next page
            print(f"  failed: {exc}")
            continue
        results[page] = {"score": score(info["rows"], rows), "rows": rows}
        print(f"  {results[page]['score']}")
    out = ROOT / "test_data" / f"day1_results_{MODEL}.json"
    out.write_text(json.dumps(results, ensure_ascii=False, indent=1))
    print(f"Saved {out.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
