# alembic/versions/0004_add_page_is_draft.py — черновики новых страниц
"""add pages.is_draft

Revision ID: 0004_page_is_draft
Revises: 0003_user_token_version
Create Date: 2026-11-29
"""
from alembic import op
import sqlalchemy as sa

revision = "0004_page_is_draft"
down_revision = "0003_user_token_version"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "pages",
        sa.Column("is_draft", sa.Boolean(), nullable=False, server_default="false"),
    )


def downgrade() -> None:
    op.remove_column("pages", "is_draft")