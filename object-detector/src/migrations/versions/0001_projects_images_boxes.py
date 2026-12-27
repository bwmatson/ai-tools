"""Projects, their images and boxes.

Databases made before Alembic already have these tables, so each is created only
if it is missing.

Revision ID: 0001
Revises:
"""

import sqlalchemy as sa
from alembic import op

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None

KEY = sa.BigInteger().with_variant(sa.Integer, "sqlite")
TEXT_LIST = sa.ARRAY(sa.Text).with_variant(sa.JSON, "sqlite")


def _key() -> sa.Column:
    return sa.Column("id", KEY, sa.Identity(always=True), primary_key=True)


def _parent(name: str, table: str) -> sa.Column:
    target = sa.ForeignKey(f"{table}.id", ondelete="CASCADE")
    return sa.Column(name, KEY, target, nullable=False)


def upgrade() -> None:
    have = set(sa.inspect(op.get_bind()).get_table_names())
    if "projects" not in have:
        op.create_table(
            "projects",
            _key(),
            sa.Column("name", sa.Text, nullable=False),
            sa.Column("folder", sa.Text, nullable=False),
            sa.Column("classes", TEXT_LIST, nullable=False),
            sa.Column(
                "created_at",
                sa.DateTime(timezone=True),
                nullable=False,
                server_default=sa.func.now(),
            ),
        )
    if "images" not in have:
        op.create_table(
            "images",
            _key(),
            _parent("project_id", "projects"),
            sa.Column("position", sa.Integer, nullable=False),
            sa.Column("path", sa.Text, nullable=False),
            sa.Column("width", sa.Integer),
            sa.Column("height", sa.Integer),
            sa.Column("done", sa.Boolean, nullable=False, server_default=sa.false()),
            sa.UniqueConstraint("project_id", "position"),
        )
    if "boxes" not in have:
        op.create_table(
            "boxes",
            _key(),
            _parent("image_id", "images"),
            sa.Column("class_name", sa.Text, nullable=False),
            sa.Column("x", sa.Double, nullable=False),
            sa.Column("y", sa.Double, nullable=False),
            sa.Column("width", sa.Double, nullable=False),
            sa.Column("height", sa.Double, nullable=False),
        )
        op.create_index("boxes_image", "boxes", ["image_id"])


def downgrade() -> None:
    for table in ("boxes", "images", "projects"):
        op.drop_table(table)
