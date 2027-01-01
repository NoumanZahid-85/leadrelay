from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class DemoEvent(StrictModel):
    event_id: UUID
    fixture_id: Literal["web-lead", "missed-call"]
    scenario: Literal[
        "happy",
        "no-consent",
        "expired-consent",
        "unsupported-area",
        "ambiguous",
        "after-hours",
        "crm-transient",
        "crm-rate-limit",
        "crm-permanent",
        "send-unknown",
    ] = "happy"


class DemoAction(StrictModel):
    action: Literal["duplicate", "reply", "book", "opt-out", "takeover"]


class JobRequest(StrictModel):
    job_id: UUID


class Callback(StrictModel):
    lead_id: UUID
    action: Literal["reply", "book", "opt-out", "takeover"]


class Reconcile(StrictModel):
    job_id: UUID
    actor: Literal["n8n-error", "owner"]
    reason: str = Field(min_length=1, max_length=120)
    correlation_id: UUID
