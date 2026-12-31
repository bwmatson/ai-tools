"""A confirmed photo's boxes may be kept only in its files.

Revision ID: 0011
Revises: 0010
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0011"
down_revision = "0010"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("images", sa.Column("kept_in", sa.Text))
    op.add_column("images", sa.Column("class_counts", JSONB().with_variant(sa.JSON, "sqlite")))


def downgrade() -> None:
    kept = sa.text("select count(*) from images where kept_in is not null")
    if op.get_bind().execute(kept).scalar():
        # They would become photos with no objects.
        raise RuntimeError("some boxes are only in files: turn every project's database on first")
    op.drop_column("images", "class_counts")
    op.drop_column("images", "kept_in")
