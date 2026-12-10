"""proof-of-resolution + nudge columns

Revision ID: d9e5f12a7c44
Revises: c7a3d94f21b0
"""
import sqlalchemy as sa
from alembic import op

revision = "d9e5f12a7c44"
down_revision = "c7a3d94f21b0"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("complaints", sa.Column("resolution_note", sa.Text(), nullable=True))
    op.add_column("complaints", sa.Column("resolution_photo_filename", sa.String(255), nullable=True))
    op.add_column("complaints", sa.Column("nudge_count", sa.Integer(), nullable=True))
    op.add_column("complaints", sa.Column("last_nudge_at", sa.DateTime(), nullable=True))


def downgrade():
    with op.batch_alter_table("complaints") as batch:
        batch.drop_column("resolution_note")
        batch.drop_column("resolution_photo_filename")
        batch.drop_column("nudge_count")
        batch.drop_column("last_nudge_at")
