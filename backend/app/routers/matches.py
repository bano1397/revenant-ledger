"""Customer-match lookup for free text (own router: no clash with /pages/{id})."""
from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.database import get_db
from app.services.name_matcher import CustomerDirectory, MatchResult, match

router = APIRouter(tags=["matches"])


@router.get("/customer-matches", response_model=MatchResult)
def customer_matches(
    db: Annotated[Session, Depends(get_db)],
    name: Annotated[str, Query(max_length=200)],
) -> MatchResult:
    """Match written text against Customers and Aliases. Blank gives status none."""
    return match(name, CustomerDirectory.load(db))
