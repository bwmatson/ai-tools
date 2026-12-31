"""The classes a person said aren't on a photo, whatever its labels say.

Revision ID: 0012
Revises: 0011
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0012"
down_revision = "0011"
branch_labels = None
depends_on = None


def upgrade() -> None:
    document = JSONB().with_variant(sa.JSON, "sqlite")
    none = sa.text("'[]'")
    op.add_column("images", sa.Column("absent", document, nullable=False, server_default=none))


def downgrade() -> None:
    op.drop_column("images", "absent")
