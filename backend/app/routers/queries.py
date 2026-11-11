"""POST /queries: voice and text questions (reminders-and-voice Req 9, 10)."""
from datetime import date

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app import dependencies
from app.config import Settings
from app.database import get_db
from app.queries import query_service
from app.schemas.query import QueryAnswer, QueryRequest

router = APIRouter(tags=["queries"])


@router.post("/queries", response_model=QueryAnswer)
def post_query(
    body: QueryRequest,
    db: Session = Depends(get_db),
    provider: dependencies.ExtractorProvider = Depends(
        dependencies.get_extractor_provider
    ),
    settings: Settings = Depends(dependencies.get_settings),
    today: date = Depends(dependencies.get_today),
) -> QueryAnswer:
    return query_service.answer_query(db, body, provider, settings, today)
