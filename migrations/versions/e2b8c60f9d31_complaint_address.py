"""complaints.address (reverse-geocoded display address)

Revision ID: e2b8c60f9d31
Revises: d9e5f12a7c44
"""
import sqlalchemy as sa
from alembic import op

revision = "e2b8c60f9d31"
down_revision = "d9e5f12a7c44"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("complaints", sa.Column("address", sa.String(255), nullable=True))


def downgrade():
    with op.batch_alter_table("complaints") as batch:
        batch.drop_column("address")
