"""How far a job is, and what it has said on the way.

Revision ID: 0005
Revises: 0004
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None

DOCUMENT = JSONB().with_variant(sa.JSON, "sqlite")


def upgrade() -> None:
    op.add_column("jobs", sa.Column("progress", sa.Double))
    op.add_column(
        "jobs", sa.Column("history", DOCUMENT, nullable=False, server_default=sa.text("'[]'"))
    )


def downgrade() -> None:
    op.drop_column("jobs", "history")
    op.drop_column("jobs", "progress")
