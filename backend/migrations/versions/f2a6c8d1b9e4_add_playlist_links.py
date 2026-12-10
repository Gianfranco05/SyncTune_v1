"""link youtube playlists to spotify playlists

Revision ID: f2a6c8d1b9e4
Revises: e8b5c2a1f4d6
Create Date: 2026-12-09 00:00:00

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "f2a6c8d1b9e4"
down_revision: Union[str, None] = "e8b5c2a1f4d6"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("syncs", sa.Column("source_playlist_id", sa.String(length=255), nullable=True))
    op.create_table(
        "playlist_links",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("youtube_playlist_id", sa.String(length=255), nullable=False),
        sa.Column("youtube_name", sa.String(length=500), nullable=False),
        sa.Column("destination_playlist_id", sa.String(length=255), nullable=False),
        sa.Column("destination_name", sa.String(length=500), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("last_synced_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("user_id", "youtube_playlist_id", "destination_playlist_id", name="uq_playlist_link"),
    )


def downgrade() -> None:
    op.drop_table("playlist_links")
    op.drop_column("syncs", "source_playlist_id")
