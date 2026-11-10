"""Unit tests for app/schemas/page_review.py (Requirements 9.1, 9.2)."""

from __future__ import annotations

import typing

import pytest
from pydantic import BaseModel, TypeAdapter, ValidationError

from app.schemas import page_review as pr
from app.schemas.page_review import (
    ArithmeticRead,
    Paginated,
    RowFields,
    RowPatch,
)


def _annotation_has_float(ann: object) -> bool:
    if ann is float:
        return True
    return any(_annotation_has_float(a) for a in typing.get_args(ann))


def test_only_bbox_fields_are_floats() -> None:
    float_fields: set[str] = set()
    for name in pr.__all__:
        obj = getattr(pr, name)
        if isinstance(obj, type) and issubclass(obj, BaseModel):
            for fname, info in obj.model_fields.items():
                if _annotation_has_float(info.annotation):
                    float_fields.add(f"{name}.{fname}")
    assert float_fields == {
        "BBoxRead.x_min",
        "BBoxRead.y_min",
        "BBoxRead.x_max",
        "BBoxRead.y_max",
    }


def test_money_fields_are_int() -> None:
    for fname in (
        "written_total_paisa",
        "computed_total_paisa",
        "difference_paisa",
    ):
        assert ArithmeticRead.model_fields[fname].annotation is int
    inner = RowFields.model_fields["amount_paisa"].annotation
    assert inner is not None
    assert inner.model_fields["current"].annotation == (int | None)
    assert inner.model_fields["ai"].annotation == (int | None)


def test_row_patch_keeps_raw_values() -> None:
    patch = RowPatch(amount_paisa=12.5, customer=True, item=None, date=7)
    assert patch.amount_paisa == 12.5 and isinstance(patch.amount_paisa, float)
    assert patch.customer is True
    assert patch.item is None
    assert patch.date == 7
    assert patch.model_fields_set == {"amount_paisa", "customer", "item", "date"}


def test_row_patch_explicit_null_differs_from_absent() -> None:
    assert RowPatch().model_fields_set == set()
    assert RowPatch(item=None).model_fields_set == {"item"}


def test_row_patch_forbids_unknown_field() -> None:
    with pytest.raises(ValidationError):
        RowPatch(bogus=1)  # type: ignore[call-arg]


def test_paginated_shape() -> None:
    page = Paginated[int](items=[1, 2], total=5, limit=2, offset=0)
    assert page.model_dump() == {"items": [1, 2], "total": 5, "limit": 2, "offset": 0}
    with pytest.raises(ValidationError):
        Paginated[int](items=["x"], total=1, limit=1, offset=0)


@pytest.mark.parametrize(
    ("alias", "good", "bad"),
    [
        (pr.Confidence, "high", "certain"),
        (pr.PageStatus, "ready_for_review", "done"),
        (pr.RowStatus, "rejected", "pending"),
        (pr.LinkStatus, "auto_exact", "auto"),
    ],
)
def test_enum_literals(alias: object, good: str, bad: str) -> None:
    adapter = TypeAdapter(alias)
    assert adapter.validate_python(good) == good
    with pytest.raises(ValidationError):
        adapter.validate_python(bad)


def test_literal_members() -> None:
    assert set(typing.get_args(pr.Confidence)) == {"high", "medium", "low"}
    assert set(typing.get_args(pr.PageStatus)) == {
        "queued",
        "reading",
        "pending_read",
        "ready_for_review",
        "reviewed",
    }
    assert set(typing.get_args(pr.RowStatus)) == {"proposed", "confirmed", "rejected"}
    assert set(typing.get_args(pr.LinkStatus)) == {
        "unresolved",
        "auto_exact",
        "shopkeeper",
    }


def test_customer_action_discriminator() -> None:
    adapter = TypeAdapter(pr.CustomerActionBody)
    assert isinstance(
        adapter.validate_python({"action": "link", "customer_id": "c1"}),
        pr.LinkCustomerBody,
    )
    assert isinstance(
        adapter.validate_python({"action": "create_new"}), pr.CreateCustomerBody
    )
    with pytest.raises(ValidationError):
        adapter.validate_python({"action": "merge"})
