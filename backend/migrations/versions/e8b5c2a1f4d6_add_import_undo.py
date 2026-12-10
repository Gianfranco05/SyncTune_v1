"""record what is needed to undo an import

Revision ID: e8b5c2a1f4d6
Revises: d7e3a9b14c52
Create Date: 2026-12-09 00:00:00

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "e8b5c2a1f4d6"
down_revision: Union[str, None] = "d7e3a9b14c52"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("syncs", sa.Column("destination_playlist_id", sa.String(length=255), nullable=True))
    op.add_column("syncs", sa.Column("undone_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("sync_items", sa.Column("removed_at", sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    op.drop_column("sync_items", "removed_at")
    op.drop_column("syncs", "undone_at")
    op.drop_column("syncs", "destination_playlist_id")
