"""Reminder settings endpoints (reminders-and-voice Req 1)."""
from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app import dependencies
from app.config import Settings
from app.database import get_db
from app.reminders import settings_service
from app.schemas.reminder import ReminderSettingsBody, ReminderSettingsRead

router = APIRouter(prefix="/customers", tags=["reminder-settings"])


@router.get("/{customer_id}/reminder-settings", response_model=ReminderSettingsRead)
def get_reminder_settings(
    customer_id: str, db: Session = Depends(get_db)
) -> ReminderSettingsRead:
    return settings_service.get_settings_view(db, customer_id)


@router.put("/{customer_id}/reminder-settings", response_model=ReminderSettingsRead)
def put_reminder_settings(
    customer_id: str,
    body: ReminderSettingsBody,
    db: Session = Depends(get_db),
    settings: Settings = Depends(dependencies.get_settings),
) -> ReminderSettingsRead:
    return settings_service.update_settings(
        db, customer_id, body, settings.default_country_code
    )
