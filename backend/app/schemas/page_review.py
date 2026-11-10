"""Pydantic request and response models for the page-review endpoints.

Money fields are always ``int`` (paisa). The only floats are the four
bounding-box coordinates. ``MatchCandidate``, ``NewCustomerSuggestion`` and
``MatchResult`` are defined in ``app.services.name_matcher`` and re-exported
here so there is one definition.
"""

from __future__ import annotations

from datetime import datetime
from typing import Annotated, Any, Generic, Literal, TypeVar

from pydantic import BaseModel, ConfigDict, Field

from app.services.name_matcher import (
    MatchCandidate,
    MatchResult,
    NewCustomerSuggestion,
)

__all__ = [
    "Confidence",
    "PageStatus",
    "RowStatus",
    "LinkStatus",
    "FieldState",
    "RowFields",
    "BBoxRead",
    "CustomerLinkRead",
    "MatchCandidate",
    "NewCustomerSuggestion",
    "MatchResult",
    "PageRowRead",
    "Notice",
    "RowEditResponse",
    "ArithmeticRead",
    "PageRead",
    "PageWithRows",
    "Paginated",
    "RowPatch",
    "LinkCustomerBody",
    "CreateCustomerBody",
    "CustomerActionBody",
    "CustomerActionResponse",
    "ConfirmAllRequest",
    "SkippedRow",
    "ConfirmAllResponse",
]

V = TypeVar("V")
T = TypeVar("T")

Confidence = Literal["high", "medium", "low"]
PageStatus = Literal["queued", "reading", "pending_read", "ready_for_review", "reviewed"]
RowStatus = Literal["proposed", "confirmed", "rejected"]
LinkStatus = Literal["unresolved", "auto_exact", "shopkeeper"]


class FieldState(BaseModel, Generic[V]):
    current: V | None
    ai: V | None
    confidence: Confidence
    unclear: bool
    edited: bool
    raw_text: str | None


class RowFields(BaseModel):
    date: FieldState[str]
    customer: FieldState[str]
    item: FieldState[str]
    amount_paisa: FieldState[int]
    type: FieldState[Literal["udhaar", "jama"]]


class BBoxRead(BaseModel):
    x_min: float
    y_min: float
    x_max: float
    y_max: float


class CustomerLinkRead(BaseModel):
    customer_id: str | None
    customer_name: str | None
    link_status: LinkStatus


class PageRowRead(BaseModel):
    row_id: str
    page_id: str
    line_number: int
    status: RowStatus
    fields: RowFields
    bbox: BBoxRead
    crop_url: str
    warnings: list[str]
    missing_fields: list[str]
    complete: bool
    eligible_for_confirm_all: bool
    customer_link: CustomerLinkRead
    match: MatchResult | None  # live for proposed rows, null otherwise
    entry_id: str | None
    entry_status: Literal["proposed", "confirmed"] | None
    duplicate_of_entry_ids: list[str]


class Notice(BaseModel):
    code: str
    message: str
    message_ur: str


class RowEditResponse(PageRowRead):
    notices: list[Notice] = Field(default_factory=list)


class ArithmeticRead(BaseModel):
    written_total_paisa: int
    computed_total_paisa: int
    difference_paisa: int
    mismatch: bool
    excluded_row_count: int


class PageRead(BaseModel):
    page_id: str
    status: PageStatus
    page_number: int | None
    year: int | None
    import_batch_id: str | None
    schema_name: str | None
    model_used: str | None
    fallback_used: bool
    models_tried: list[str]
    arithmetic: ArithmeticRead | None
    warnings: list[str]
    last_error_code: str | None
    read_attempts: int
    row_counts: dict[Literal["proposed", "confirmed", "rejected"], int]
    created_at: datetime


class PageWithRows(PageRead):
    rows: list[PageRowRead]


class Paginated(BaseModel, Generic[T]):
    items: list[T]
    total: int
    limit: int
    offset: int


class RowPatch(BaseModel):
    """Any-typed on purpose; validated by ``row_rules.validate_patch``.

    Presence is detected with ``model_fields_set``.
    """

    model_config = ConfigDict(extra="forbid")

    date: Any = None
    customer: Any = None
    item: Any = None
    amount_paisa: Any = None
    type: Any = None


class LinkCustomerBody(BaseModel):
    action: Literal["link"]
    customer_id: str
    save_alias: bool = False


class CreateCustomerBody(BaseModel):
    action: Literal["create_new"]
    name: str | None = None
    save_alias: bool = False


CustomerActionBody = Annotated[
    LinkCustomerBody | CreateCustomerBody, Field(discriminator="action")
]


class CustomerActionResponse(BaseModel):
    row: PageRowRead
    customer_id: str
    customer_created: bool
    alias_saved: bool


class ConfirmAllRequest(BaseModel):
    acknowledge_total_mismatch: bool = False


class SkippedRow(BaseModel):
    row_id: str
    reason: str


class ConfirmAllResponse(BaseModel):
    confirmed: list[str]
    skipped: list[SkippedRow]
    confirmed_count: int
    skipped_count: int
