# Ghost Reader

Ghost Reader reads a photo of a handwritten register page (khata, bahi khata, milk book) into proposed rows with a confidence for every field. It is a standalone Python 3.12+ package and an MCP server (`ghost-reader-mcp`) used by Revenant Ledger.

Installation, configuration, the MCP tools, error types and the review rules are documented in [POWER/POWER.md](POWER/POWER.md).

```
pip install ./ghost_reader
```

Run the tests (no live Gemini calls) from this folder:

```
python -m pytest
```

License: MIT (see the repository `LICENSE`).
