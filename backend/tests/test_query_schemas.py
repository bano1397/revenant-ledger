from app.schemas.query import IntentRead, QueryAnswer, QueryRequest, TopOverdueItem


def test_request_distinguishes_absent_from_null():
    absent = QueryRequest.model_validate({"text": "x"})
    null = QueryRequest.model_validate({"text": "x", "customer_id": None})
    assert "customer_id" not in absent.model_fields_set
    assert "customer_id" in null.model_fields_set


def test_request_accepts_any_types_and_extras():
    r = QueryRequest.model_validate({"text": 5, "answer_language": [], "foo_paisa": 1.5})
    assert r.text == 5
    assert r.model_extra == {"foo_paisa": 1.5}


def test_answer_serialises_all_keys():
    a = QueryAnswer(
        intent=IntentRead(kind="top_overdue"),
        parser_used="fallback",
        answer_language="english",
        direction="ltr",
        answer_text="Oldest debts:",
        message_ur="x",
        items=[
            TopOverdueItem(
                customer_id="c1",
                customer_name="Ali",
                balance_paisa=12500,
                days_overdue=3,
                oldest_unpaid_date="2026-10-03",
            )
        ],
    )
    d = a.model_dump()
    assert set(d) == {
        "intent", "parser_used", "match_status", "answer_language", "direction",
        "answer_text", "message_ur", "candidates", "customer_id", "customer_name",
        "balance_paisa", "is_advance", "days_overdue", "oldest_unpaid_date",
        "total_outstanding_paisa", "customer_count", "items",
    }
    assert d["match_status"] is None
    assert d["candidates"] == []


def test_money_values_stay_integers():
    a = QueryAnswer(
        intent=IntentRead(kind="total_outstanding"),
        parser_used="gemini",
        answer_language="urdu",
        direction="rtl",
        answer_text="t",
        total_outstanding_paisa=125000,
        customer_count=2,
    )
    d = a.model_dump()
    assert isinstance(d["total_outstanding_paisa"], int)
    assert isinstance(d["customer_count"], int)
