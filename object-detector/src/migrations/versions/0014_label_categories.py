"""What a project does with each category of image-level label.

Revision ID: 0014
Revises: 0013
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0014"
down_revision = "0013"
branch_labels = None
depends_on = None


def upgrade() -> None:
    document = JSONB().with_variant(sa.JSON, "sqlite")
    none = sa.text("'{}'")
    op.add_column(
        "projects", sa.Column("categories", document, nullable=False, server_default=none)
    )


def downgrade() -> None:
    op.drop_column("projects", "categories")
