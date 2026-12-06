"""engagement columns: complaints.resolution_feedback(+_at), users.last_seen_at

Revision ID: c7a3d94f21b0
Revises: b4f2c91d5e07
"""
import sqlalchemy as sa
from alembic import op

revision = "c7a3d94f21b0"
down_revision = "b4f2c91d5e07"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("complaints", sa.Column("resolution_feedback", sa.String(20), nullable=True))
    op.add_column("complaints", sa.Column("resolution_feedback_at", sa.DateTime(), nullable=True))
    op.add_column("users", sa.Column("last_seen_at", sa.DateTime(), nullable=True))


def downgrade():
    with op.batch_alter_table("complaints") as batch:
        batch.drop_column("resolution_feedback")
        batch.drop_column("resolution_feedback_at")
    with op.batch_alter_table("users") as batch:
        batch.drop_column("last_seen_at")
