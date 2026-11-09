"""Pydantic schemas for customers, aliases and merge requests."""
from datetime import datetime

from pydantic import BaseModel


class CustomerCreate(BaseModel):
    name: str


class CustomerUpdate(BaseModel):
    name: str


class CustomerRead(BaseModel):
    id: str
    name: str
    created_at: datetime
    deleted: bool

    model_config = {"from_attributes": True}


class AliasCreate(BaseModel):
    alias: str


class AliasRead(BaseModel):
    id: str
    customer_id: str
    alias: str
    created_at: datetime

    model_config = {"from_attributes": True}


class MergeRequest(BaseModel):
    source_customer_id: str
    target_customer_id: str
