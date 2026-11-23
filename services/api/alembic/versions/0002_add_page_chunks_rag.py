# alembic/versions/0002_add_page_chunks_rag.py — добавление таблицы page_chunks для RAG
"""add page_chunks for RAG

Revision ID: 0002_add_page_chunks_rag
Revises: 0001_initial
Create Date: 2026-11-23
"""
from alembic import op
import sqlalchemy as sa
from pgvector.sqlalchemy import Vector

revision = "0002_add_page_chunks_rag"
down_revision = "0001_initial"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # создаем расширения vector и pg_trgm
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")
    op.execute("CREATE EXTENSION IF NOT EXISTS pg_trgm")

    op.create_table(
        "page_chunks",
        sa.Column("id", sa.BigInteger, primary_key=True, autoincrement=True),
        sa.Column(
            "page_id",
            sa.BigInteger,
            sa.ForeignKey("pages.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("chunk_index", sa.Integer, nullable=False),
        sa.Column("heading_path", sa.Text, nullable=False),
        sa.Column("section_name", sa.Text),
        sa.Column("content", sa.Text, nullable=False),
        sa.Column("token_count", sa.Integer, nullable=False, server_default="0"),
        sa.Column("embedding", Vector(1536), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
    )

    op.create_index("ix_page_chunks_page_id", "page_chunks", ["page_id"])

    # HNSW индекс для семантического поиска
    op.execute("""
        CREATE INDEX ix_page_chunks_embedding_hnsw
        ON page_chunks USING hnsw (embedding vector_cosine_ops)
        WITH (m = 16, ef_construction = 64)
    """)

    # GIN индекс для полнотекстового поиска по русскому языку
    op.execute("""
        CREATE INDEX ix_page_chunks_fts
        ON page_chunks USING gin (to_tsvector('russian', content))
    """)


def downgrade() -> None:
    op.drop_table("page_chunks")
