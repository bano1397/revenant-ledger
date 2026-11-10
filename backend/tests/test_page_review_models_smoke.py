"""Minimal import/metadata smoke check for the page-review models (full tests: task 5.2)."""
from app.database import Base


def test_page_review_tables_registered():
    import app.models  # noqa: F401

    for name in ("import_batches", "pages", "page_rows", "audit_reports"):
        assert name in Base.metadata.tables
    cols = Base.metadata.tables["page_rows"].c
    assert "amount_paisa_current" in cols and "type_edited" in cols
    assert Base.metadata.tables["audit_reports"].c.page_id.unique
