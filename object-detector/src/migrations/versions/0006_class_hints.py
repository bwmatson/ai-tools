"""How to look for each class, and what has looked at each photo.

Revision ID: 0006
Revises: 0005
"""

import sqlalchemy as sa
from alembic import op
from src.db.tables import Document

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "projects",
        sa.Column("class_hints", Document, nullable=False, server_default=sa.text("'{}'")),
    )
    op.add_column("images", sa.Column("suggested_by", sa.Text))


def downgrade() -> None:
    op.drop_column("images", "suggested_by")
    op.drop_column("projects", "class_hints")
