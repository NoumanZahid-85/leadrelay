"""Outbound ports. Only the local ledger is wired into the application."""

from dataclasses import dataclass
from typing import Protocol

from app.models import Effect


@dataclass(frozen=True)
class Action:
    business: str
    lead_id: str
    action: str
    scenario: str
    source_event: str | None = None
    lookup_only: bool = False

    @property
    def key(self):
        # Historical demo effects retain their original key.
        prefix = "" if self.business == "demo" else self.business + ":"
        return f"{prefix}{self.lead_id}:{self.action}"


@dataclass(frozen=True)
class CRMResult:
    external_id: str | None = None
    retry_after: int | None = None
    uncertain: bool = False


class CRM(Protocol):
    def upsert(self, action: Action, attempt: int) -> CRMResult: ...


class Messaging(Protocol):
    def send(self, action: Action) -> str | None: ...
    def lookup(self, action: Action) -> str | None: ...


class MockLedger:
    def __init__(self, db, stamp):
        self.db = db
        self.stamp = stamp

    def record(self, action, kind):
        if self.db.get(Effect, action.key) is None:
            self.db.add(
                Effect(key=action.key, lead_id=action.lead_id, kind=kind, occurred_at=self.stamp)
            )

    def upsert(self, action, attempt):
        if action.scenario == "crm-permanent":
            return CRMResult()
        if attempt < 3 and action.scenario in ("crm-transient", "crm-rate-limit"):
            return CRMResult(retry_after=10 if action.scenario == "crm-rate-limit" else 0)
        self.record(action, "crm")
        return CRMResult(external_id=f"mock-crm-{action.lead_id}")

    def send(self, action):
        self.record(action, "message")
        if action.scenario == "send-unknown" and action.action == "initial":
            return None
        return action.key

    def lookup(self, action):
        effect = self.db.get(Effect, action.key)
        if effect and effect.kind == "message" and effect.lead_id == action.lead_id:
            return effect.key
        return None
