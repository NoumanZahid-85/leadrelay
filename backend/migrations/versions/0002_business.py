"""Scope replay and quota keys, preserving historical demo rows."""

import sqlalchemy as sa
from alembic import op

revision = "0002"
down_revision = "0001"


def upgrade():
    op.add_column("outbox", sa.Column("message_reference", sa.String(128), nullable=True))
    # Rebuild only these two leaf tables so SQLite and PostgreSQL agree.
    for table, columns in (
        (
            "internal_receipts",
            [
                sa.Column("event_id", sa.String(36), primary_key=True),
                sa.Column("payload_hash", sa.String(64), nullable=False),
                sa.Column("response", sa.JSON(), nullable=False),
            ],
        ),
        (
            "daily_quota",
            [
                sa.Column("day", sa.String(10), primary_key=True),
                sa.Column("count", sa.Integer(), nullable=False),
            ],
        ),
    ):
        new = table + "_scoped"
        op.create_table(new, sa.Column("tenant", sa.String(32), primary_key=True), *columns)
        fields = ", ".join(col.name for col in columns)
        op.execute(f"INSERT INTO {new} (tenant, {fields}) SELECT 'demo', {fields} FROM {table}")
        op.drop_table(table)
        op.rename_table(new, table)
    op.create_table(
        "alerts",
        sa.Column("job_id", sa.String(36), sa.ForeignKey("outbox.id"), primary_key=True),
        sa.Column("reason", sa.String(32), primary_key=True),
        sa.Column("occurred_at", sa.Integer(), nullable=False),
    )


def downgrade():
    raise NotImplementedError("Tenant keys cannot safely be merged into global keys")
