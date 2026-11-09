"""String enums shared by entry schemas."""

from enum import Enum


class EntryTypeEnum(str, Enum):
    """udhaar: credit given (increases balance). jama: payment received (decreases it)."""

    udhaar = "udhaar"
    jama = "jama"


class EntryStatusEnum(str, Enum):
    proposed = "proposed"
    confirmed = "confirmed"


class ConfidenceEnum(str, Enum):
    high = "high"
    medium = "medium"
    low = "low"
