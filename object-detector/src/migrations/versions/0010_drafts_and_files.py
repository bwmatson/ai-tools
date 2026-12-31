"""Drafts apart from confirmed photos, and the files their boxes are saved in.

Revision ID: 0010
Revises: 0009
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0010"
down_revision = "0009"
branch_labels = None
depends_on = None

Document = JSONB().with_variant(sa.JSON, "sqlite")


def _flag(name: str) -> sa.Column:
    return sa.Column(name, sa.Boolean, nullable=False, server_default=sa.false())


def _count(name: str) -> sa.Column:
    return sa.Column(name, sa.Integer, nullable=False, server_default=sa.text("0"))


def upgrade() -> None:
    empty = sa.text("'{}'")
    op.add_column("projects", sa.Column("saving", Document, nullable=False, server_default=empty))
    for column in (_flag("draft"), _flag("confirmed"), _count("revision"), _count("written")):
        op.add_column("images", column)
    op.add_column("images", sa.Column("write_error", sa.Text))
    # What counted as labelled was finished with; other boxes a person has are a draft.
    op.execute("update images set confirmed = done")
    op.execute(
        "update images set draft = true where not done and id in "
        "(select image_id from boxes where not suggested)"
    )


def downgrade() -> None:
    for name in ("write_error", "written", "revision", "confirmed", "draft"):
        op.drop_column("images", name)
    op.drop_column("projects", "saving")
