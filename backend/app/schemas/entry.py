"""Entry request/response schemas.

Money is integer paisa only. ``StrictInt`` rejects floats (``100.5``, ``100.0``),
numeric strings and bools, so they surface as HTTP 422.
"""

from datetime import datetime
from typing import Optional

from pydantic import BaseModel, StrictInt, field_validator, model_validator

from .entry_enums import ConfidenceEnum, EntryStatusEnum, EntryTypeEnum


def _check_positive(v: int) -> int:
    if isinstance(v, bool) or not isinstance(v, int) or v <= 0:
        raise ValueError("amount_paisa must be a positive integer")
    return v


class EntryCreate(BaseModel):
    customer_id: str
    amount_paisa: StrictInt
    entry_type: EntryTypeEnum
    entry_date: str  # ISO 8601 YYYY-MM-DD
    source: str
    notes: Optional[str] = None
    # Only honoured when source == "manual"; the service layer ignores it otherwise.
    initial_status: Optional[EntryStatusEnum] = None

    # Required when source is not "manual".
    confidence_amount: Optional[ConfidenceEnum] = None
    confidence_type: Optional[ConfidenceEnum] = None
    confidence_date: Optional[ConfidenceEnum] = None

    @field_validator("amount_paisa")
    @classmethod
    def must_be_positive_integer(cls, v: int) -> int:
        return _check_positive(v)

    @model_validator(mode="after")
    def validate_confidence_for_photo_source(self) -> "EntryCreate":
        if self.source != "manual" and (
            self.confidence_amount is None
            or self.confidence_type is None
            or self.confidence_date is None
        ):
            raise ValueError(
                "confidence_amount, confidence_type, and confidence_date are "
                "required for photo-sourced entries"
            )
        return self


class EntryRead(BaseModel):
    id: str
    customer_id: str
    amount_paisa: int
    entry_type: EntryTypeEnum
    entry_date: str
    source: str
    status: EntryStatusEnum
    notes: Optional[str]
    deleted: bool
    created_at: datetime
    confidence_amount: Optional[ConfidenceEnum]
    confidence_type: Optional[ConfidenceEnum]
    confidence_date: Optional[ConfidenceEnum]

    model_config = {"from_attributes": True}


class EntryUpdate(BaseModel):
    amount_paisa: Optional[StrictInt] = None
    entry_type: Optional[EntryTypeEnum] = None
    entry_date: Optional[str] = None
    notes: Optional[str] = None

    @field_validator("amount_paisa")
    @classmethod
    def must_be_positive_integer(cls, v: Optional[int]) -> Optional[int]:
        return v if v is None else _check_positive(v)
