"""Where the champion disagrees with the labels.

Revision ID: 0007
Revises: 0006
"""

import sqlalchemy as sa
from alembic import op
from src.db.tables import Key

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "findings",
        sa.Column("id", Key, sa.Identity(always=True), primary_key=True),
        sa.Column("image_id", Key, sa.ForeignKey("images.id", ondelete="CASCADE"), nullable=False),
        sa.Column("kind", sa.Text, nullable=False),
        sa.Column("class_name", sa.Text, nullable=False),
        sa.Column("x", sa.Double, nullable=False),
        sa.Column("y", sa.Double, nullable=False),
        sa.Column("width", sa.Double, nullable=False),
        sa.Column("height", sa.Double, nullable=False),
        sa.Column("score", sa.Double, nullable=False),
        sa.Column("dismissed", sa.Boolean, nullable=False, server_default=sa.false()),
    )
    op.create_index("findings_image", "findings", ["image_id"])


def downgrade() -> None:
    op.drop_table("findings")
