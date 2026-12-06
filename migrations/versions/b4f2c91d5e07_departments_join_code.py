"""departments.join_code - official invite codes for authority self-registration.

Revision ID: b4f2c91d5e07
Revises: 1a76cec83732
Create Date: 2026-10-14
"""
import sqlalchemy as sa
from alembic import op

revision = "b4f2c91d5e07"
down_revision = "1a76cec83732"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("departments", sa.Column("join_code", sa.String(20), nullable=True))


def downgrade():
    with op.batch_alter_table("departments") as batch:
        batch.drop_column("join_code")
