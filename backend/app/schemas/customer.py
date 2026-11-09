"""Pydantic schemas for customers, aliases and merge requests."""
from datetime import datetime

from pydantic import BaseModel, field_validator


def _non_blank(v: str) -> str:
    if not v.strip():
        raise ValueError("name must not be empty or whitespace")
    return v


class CustomerCreate(BaseModel):
    name: str

    _check_name = field_validator("name")(_non_blank)


class CustomerUpdate(BaseModel):
    name: str

    _check_name = field_validator("name")(_non_blank)


class CustomerRead(BaseModel):
    id: str
    name: str
    created_at: datetime
    deleted: bool

    model_config = {"from_attributes": True}


class AliasCreate(BaseModel):
    alias: str

    @field_validator("alias")
    @classmethod
    def _check_alias(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("alias must not be empty or whitespace")
        return v.strip()


class AliasRead(BaseModel):
    id: str
    customer_id: str
    alias: str
    created_at: datetime

    model_config = {"from_attributes": True}


class MergeRequest(BaseModel):
    source_customer_id: str
    target_customer_id: str
