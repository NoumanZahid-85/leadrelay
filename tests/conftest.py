import os
import sys
from pathlib import Path
from uuid import uuid4

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

import pytest
from alembic import command
from alembic.config import Config
from app.config import Settings
from app.db import connect, database_url
from app.main import create_app
from fastapi.testclient import TestClient
from sqlalchemy import text

ROOT = Path(__file__).resolve().parents[1]
INTERNAL_KEY = "test-internal-key-" + "a" * 32
OUTBOUND_KEY = "test-outbound-key-" + "b" * 32


@pytest.fixture
def settings(tmp_path):
    postgres = os.environ.get("LEADRELAY_TEST_DATABASE_URL")
    engine = None
    url = f"sqlite:///{tmp_path / 'demo.db'}"
    if postgres:
        if database_url(postgres).get_backend_name() != "postgresql":
            pytest.fail("LEADRELAY_TEST_DATABASE_URL must use PostgreSQL")
        schema = "leadrelay_test_" + uuid4().hex
        engine, _ = connect(postgres)
        with engine.begin() as db:
            db.execute(text(f'CREATE SCHEMA "{schema}"'))
        url = database_url(postgres).update_query_dict(
            {"options": f"-csearch_path={schema}"}
        )
        url = url.render_as_string(hide_password=False)
    result = Settings(
        _env_file=None,
        n8n_ingest_url="",
        database_url=url,
        internal_signing_key=INTERNAL_KEY,
        n8n_signing_key=OUTBOUND_KEY,
    )
    try:
        yield result
    finally:
        if engine:
            with engine.begin() as db:
                db.execute(text(f'DROP SCHEMA "{schema}" CASCADE'))
            engine.dispose()


@pytest.fixture
def app(settings):
    config = Config(str(ROOT / "backend/alembic.ini"))
    config.attributes["database_url"] = settings.database_url
    command.upgrade(config, "head")
    command.upgrade(config, "head")
    app = create_app(settings)
    yield app
    app.state.engine.dispose()


@pytest.fixture
def client(app):
    with TestClient(app) as client:
        yield client
