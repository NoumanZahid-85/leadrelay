from datetime import UTC, datetime, timedelta
from io import StringIO
from uuid import uuid4

from alembic import command
from alembic.config import Config
from app import service
from app.models import Effect, Receipt
from app.schemas import DemoEvent
from conftest import ROOT
from sqlalchemy import func, select


def test_100_receipts_with_replays_have_100_message_effects(app, settings, monkeypatch):
    # Spread the storage rehearsal across two UTC days; the public daily cap
    # remains 50 and is never disabled to accommodate this test.
    class DemoClock:
        day = datetime(2026, 12, 1, tzinfo=UTC)

        @classmethod
        def now(cls, _):
            return cls.day

    monkeypatch.setattr(service, "datetime", DemoClock)
    for day in range(2):
        DemoClock.day = datetime(2026, 12, 1, tzinfo=UTC) + timedelta(days=day)
        for _ in range(50):
            event = DemoEvent(event_id=uuid4(), fixture_id="missed-call")
            with app.state.sessions.begin() as db:
                first = service.accept(db, event, settings)
            with app.state.sessions.begin() as db:
                replay = service.accept(db, event, settings)
                assert replay["receipt_id"] == first["receipt_id"]
                job = service.status(db, service.lock_lead(db, first["receipt_id"]))[
                    "jobs"
                ][0]
                assert service.route(db, job["job_id"])["route"] == "eligible"
                assert service.deliver(db, job["job_id"])["status"] == "sent"
                assert service.deliver(db, job["job_id"])["status"] == "sent"
    with app.state.sessions() as db:
        assert db.scalar(select(func.count()).select_from(Receipt)) == 100
        assert (
            db.scalar(
                select(func.count()).select_from(Effect).where(Effect.kind == "message")
            )
            == 100
        )


def test_postgresql_migration_compiles_offline():
    output = StringIO()
    config = Config(str(ROOT / "backend/alembic.ini"), output_buffer=output)
    config.attributes["database_url"] = "postgresql+psycopg://unused/unused"
    command.upgrade(config, "head", sql=True)
    ddl = output.getvalue()
    assert "CREATE TABLE receipts" in ddl
    assert "CREATE TABLE outbox" in ddl
    assert "UNIQUE (tenant, source, event_id)" in ddl
