"""persist review candidates so a pending sync can be resumed

Revision ID: c4a1f2d9e7b3
Revises: bbe87954099f
Create Date: 2026-12-09 00:00:00

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "c4a1f2d9e7b3"
down_revision: Union[str, None] = "bbe87954099f"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Additive and nullable: rows saved before this stay valid, with NULL
    # meaning "candidates were never stored, search again".
    op.add_column("sync_items", sa.Column("channel_title", sa.String(length=500), nullable=True))
    op.add_column("sync_items", sa.Column("duration_ms", sa.Integer(), nullable=True))
    op.add_column("sync_items", sa.Column("candidates", sa.JSON(), nullable=True))


def downgrade() -> None:
    op.drop_column("sync_items", "candidates")
    op.drop_column("sync_items", "duration_ms")
    op.drop_column("sync_items", "channel_title")
