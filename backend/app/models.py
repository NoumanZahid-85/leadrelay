from sqlalchemy import JSON, Boolean, ForeignKey, Index, Integer, String, UniqueConstraint
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    pass


class Receipt(Base):
    __tablename__ = "receipts"
    __table_args__ = (UniqueConstraint("tenant", "source", "event_id"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    tenant: Mapped[str] = mapped_column(String(32), default="demo")
    source: Mapped[str] = mapped_column(String(20))
    event_id: Mapped[str] = mapped_column(String(36))
    payload_hash: Mapped[str] = mapped_column(String(64))
    received_at: Mapped[int] = mapped_column(Integer)


class Lead(Base):
    __tablename__ = "leads"
    id: Mapped[str] = mapped_column(ForeignKey("receipts.id"), primary_key=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    expires_at: Mapped[int] = mapped_column(Integer)
    fixture: Mapped[str] = mapped_column(String(32))
    scenario: Mapped[str] = mapped_column(String(32))
    consent: Mapped[bool] = mapped_column(Boolean)
    consent_evidence: Mapped[dict] = mapped_column(JSON)
    status: Mapped[str] = mapped_column(String(32), default="accepted")
    suppressed: Mapped[bool] = mapped_column(Boolean, default=False)
    actions: Mapped[int] = mapped_column(Integer, default=0)
    crm_reference: Mapped[str | None] = mapped_column(String(64), nullable=True)


class Job(Base):
    __tablename__ = "outbox"
    __table_args__ = (
        UniqueConstraint("lead_id", "action"),
        Index("ix_outbox_due", "status", "due_at"),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    lead_id: Mapped[str] = mapped_column(ForeignKey("leads.id"))
    action: Mapped[str] = mapped_column(String(20))
    status: Mapped[str] = mapped_column(String(20), default="pending")
    due_at: Mapped[int] = mapped_column(Integer)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    dispatch_attempts: Mapped[int] = mapped_column(Integer, default=0)
    message_reference: Mapped[str | None] = mapped_column(String(128), nullable=True)
    dispatch_after: Mapped[int] = mapped_column(Integer, default=0)


class Attempt(Base):
    __tablename__ = "attempts"
    __table_args__ = (UniqueConstraint("job_id", "number"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    job_id: Mapped[str] = mapped_column(ForeignKey("outbox.id"))
    number: Mapped[int] = mapped_column(Integer)
    outcome: Mapped[str] = mapped_column(String(32))
    occurred_at: Mapped[int] = mapped_column(Integer)


class Effect(Base):
    """The durable mock provider ledger; effect keys are provider idempotency keys."""

    __tablename__ = "mock_effects"
    key: Mapped[str] = mapped_column(String(80), primary_key=True)
    lead_id: Mapped[str] = mapped_column(ForeignKey("leads.id"))
    kind: Mapped[str] = mapped_column(String(20))
    occurred_at: Mapped[int] = mapped_column(Integer)


class Audit(Base):
    __tablename__ = "audit"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    lead_id: Mapped[str] = mapped_column(ForeignKey("leads.id"), index=True)
    kind: Mapped[str] = mapped_column(String(40))
    occurred_at: Mapped[int] = mapped_column(Integer)
    details: Mapped[dict] = mapped_column(JSON, default=dict)


class InternalReceipt(Base):
    __tablename__ = "internal_receipts"
    tenant: Mapped[str] = mapped_column(String(32), primary_key=True)
    event_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    payload_hash: Mapped[str] = mapped_column(String(64))
    response: Mapped[dict] = mapped_column(JSON)


class DailyQuota(Base):
    __tablename__ = "daily_quota"
    tenant: Mapped[str] = mapped_column(String(32), primary_key=True)
    day: Mapped[str] = mapped_column(String(10), primary_key=True)
    count: Mapped[int] = mapped_column(Integer)


class Alert(Base):
    __tablename__ = "alerts"
    job_id: Mapped[str] = mapped_column(ForeignKey("outbox.id"), primary_key=True)
    reason: Mapped[str] = mapped_column(String(32), primary_key=True)
    occurred_at: Mapped[int] = mapped_column(Integer)
