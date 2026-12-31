"""Which of a project's photos are being worked through, and their label files' labels.

Revision ID: 0009
Revises: 0008
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0009"
down_revision = "0008"
branch_labels = None
depends_on = None

Document = JSONB().with_variant(sa.JSON, "sqlite")


def upgrade() -> None:
    empty = sa.text("'{}'")
    op.add_column("projects", sa.Column("mode", Document, nullable=False, server_default=empty))
    op.add_column("images", sa.Column("labels", Document, nullable=False, server_default=empty))
    op.add_column("images", sa.Column("mode_rank", sa.Integer))


def downgrade() -> None:
    op.drop_column("images", "mode_rank")
    op.drop_column("images", "labels")
    op.drop_column("projects", "mode")
