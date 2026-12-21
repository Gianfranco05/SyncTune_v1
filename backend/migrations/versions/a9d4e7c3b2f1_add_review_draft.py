"""keep the user's choices of an unconfirmed review

Revision ID: a9d4e7c3b2f1
Revises: f2a6c8d1b9e4
Create Date: 2026-12-21 00:00:00

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "a9d4e7c3b2f1"
down_revision: Union[str, None] = "f2a6c8d1b9e4"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("sync_items", sa.Column("draft", sa.JSON(), nullable=True))


def downgrade() -> None:
    op.drop_column("sync_items", "draft")
