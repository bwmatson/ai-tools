"""Suggested boxes, and the worker's job queue.

Some databases already have both (made before Alembic), so each is added only if
it is missing.

Revision ID: 0002
Revises: 0001
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None

KEY = sa.BigInteger().with_variant(sa.Integer, "sqlite")
DOCUMENT = JSONB().with_variant(sa.JSON, "sqlite")


def upgrade() -> None:
    inspector = sa.inspect(op.get_bind())
    if "suggested" not in {column["name"] for column in inspector.get_columns("boxes")}:
        op.add_column(
            "boxes",
            sa.Column("suggested", sa.Boolean, nullable=False, server_default=sa.false()),
        )
    if "jobs" not in inspector.get_table_names():
        op.create_table(
            "jobs",
            sa.Column("id", KEY, sa.Identity(always=True), primary_key=True),
            sa.Column("kind", sa.Text, nullable=False),
            sa.Column("params", DOCUMENT, nullable=False),
            sa.Column("status", sa.Text, nullable=False, server_default=sa.text("'queued'")),
            sa.Column("message", sa.Text, nullable=False, server_default=sa.text("''")),
            sa.Column("result", DOCUMENT),
            sa.Column(
                "created_at",
                sa.DateTime(timezone=True),
                nullable=False,
                server_default=sa.func.now(),
            ),
        )


def downgrade() -> None:
    op.drop_table("jobs")
    op.drop_column("boxes", "suggested")
