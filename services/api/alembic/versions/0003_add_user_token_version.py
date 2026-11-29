# alembic/versions/0003_add_user_token_version.py — инвалидация сессий
"""add users.token_version

Revision ID: 0003_user_token_version
Revises: 0002_add_page_chunks_rag
Create Date: 2026-11-29
"""
from alembic import op
import sqlalchemy as sa

revision = "0003_user_token_version"
down_revision = "0002_add_page_chunks_rag"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "users",
        sa.Column("token_version", sa.Integer(), nullable=False, server_default="0"),
    )


def downgrade() -> None:
    op.remove_column("users", "token_version")