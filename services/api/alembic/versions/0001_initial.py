# alembic/versions/0001_initial.py — начальная миграция (соответствует models.py)
"""initial schema

Revision ID: 0001_initial
Revises:
Create Date: 2026-11-19
"""
from alembic import op
import sqlalchemy as sa

revision = "0001_initial"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    # users
    op.create_table(
        "users",
        sa.Column("id", sa.BigInteger, primary_key=True),
        sa.Column("nickname", sa.Text, nullable=False),
        sa.Column("nickname_norm", sa.Text, nullable=False, unique=True),
        sa.Column("email_hash", sa.Text, nullable=False, unique=True),
        sa.Column("email_domain", sa.Text, nullable=False),
        sa.Column("password_hash", sa.Text, nullable=False),
        sa.Column("status", sa.Text, nullable=False, server_default="active"),
        sa.Column("trust_level", sa.SmallInteger, nullable=False, server_default="0"),
        sa.Column("created_at", sa.DateTime(timezone=True),
                  server_default=sa.func.now(), nullable=False),
        sa.Column("last_login_at", sa.DateTime(timezone=True)),
        sa.Column("deleted_at", sa.DateTime(timezone=True)),
        sa.CheckConstraint("trust_level BETWEEN 0 AND 3", name="ck_users_trust"),
        sa.CheckConstraint("status IN ('active','banned','deleted')", name="ck_users_status"),
        sa.Index("ix_users_status", "status"),
    )

    # roles
    op.create_table(
        "roles",
        sa.Column("id", sa.SmallInteger, primary_key=True, autoincrement=True),
        sa.Column("code", sa.Text, nullable=False, unique=True),
    )
    op.execute("INSERT INTO roles(code) VALUES ('author'),('moderator'),('admin') "
               "ON CONFLICT DO NOTHING")

    # user_roles
    op.create_table(
        "user_roles",
        sa.Column("user_id", sa.BigInteger,
                  sa.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("role_id", sa.SmallInteger,
                  sa.ForeignKey("roles.id", ondelete="RESTRICT"), primary_key=True),
        sa.Column("granted_by", sa.BigInteger, sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("granted_at", sa.DateTime(timezone=True),
                  server_default=sa.func.now(), nullable=False),
    )

    # pages
    op.create_table(
        "pages",
        sa.Column("id", sa.BigInteger, primary_key=True),
        sa.Column("slug", sa.Text, nullable=False, unique=True),
        sa.Column("path", sa.Text, nullable=False, unique=True),
        sa.Column("title", sa.Text, nullable=False),
        sa.Column("nav_path", sa.Text),
        sa.Column("last_commit", sa.Text),
        sa.Column("last_edited_by", sa.BigInteger, sa.ForeignKey("users.id")),
        sa.Column("last_edited_at", sa.DateTime(timezone=True)),
        sa.Column("content_hash", sa.Text),
        sa.Index("ix_pages_last_edit", "last_edited_at"),
    )

    # suggested_edits
    op.create_table(
        "suggested_edits",
        sa.Column("id", sa.BigInteger, primary_key=True),
        sa.Column("page_id", sa.BigInteger,
                  sa.ForeignKey("pages.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("author_id", sa.BigInteger,
                  sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("base_commit", sa.Text),
        sa.Column("proposed_md", sa.Text, nullable=False),
        sa.Column("diff_hash", sa.Text),
        sa.Column("status", sa.Text, nullable=False, server_default="pending"),
        sa.Column("comment", sa.Text),
        sa.Column("reviewed_by", sa.BigInteger, sa.ForeignKey("users.id")),
        sa.Column("reviewed_at", sa.DateTime(timezone=True)),
        sa.Column("review_comment", sa.Text),
        sa.Column("merge_commit", sa.Text),
        sa.Column("is_new_page", sa.Boolean, nullable=False, server_default="false"),
        sa.Column("new_nav_path", sa.Text),
        sa.Column("created_at", sa.DateTime(timezone=True),
                  server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True),
                  server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint(
            "status IN ('pending','merging','approved','rejected','withdrawn','expired')",
            name="ck_edits_status",
        ),
        sa.Index("ix_edits_pending", "status", "created_at"),
        sa.Index("ix_edits_author", "author_id", "status"),
        sa.Index("ix_edits_page", "page_id", "status"),
    )

    # moderator_actions
    op.create_table(
        "moderator_actions",
        sa.Column("id", sa.BigInteger, primary_key=True),
        sa.Column("moderator_id", sa.BigInteger,
                  sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("action", sa.Text, nullable=False),
        sa.Column("target_type", sa.Text, nullable=False),
        sa.Column("target_id", sa.BigInteger, nullable=False),
        sa.Column("reason", sa.Text, nullable=False),
        sa.Column("meta", sa.Text, nullable=False, server_default="{}"),
        sa.Column("created_at", sa.DateTime(timezone=True),
                  server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint(
            "action IN ('approve','reject','warning','ban','unban','edit_trust','role_change')",
            name="ck_mod_actions",
        ),
        sa.Index("ix_modlog_created", "created_at"),
        sa.Index("ix_modlog_target", "target_type", "target_id"),
    )

    # bans
    op.create_table(
        "bans",
        sa.Column("id", sa.BigInteger, primary_key=True),
        sa.Column("user_id", sa.BigInteger,
                  sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("banned_by", sa.BigInteger, sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("reason", sa.Text, nullable=False),
        sa.Column("starts_at", sa.DateTime(timezone=True),
                  server_default=sa.func.now(), nullable=False),
        sa.Column("until_at", sa.DateTime(timezone=True)),
        sa.Column("active", sa.Boolean, nullable=False, server_default="true"),
        sa.Column("created_at", sa.DateTime(timezone=True),
                  server_default=sa.func.now(), nullable=False),
        sa.Index("uq_bans_active", "user_id", unique=True,
                 postgresql_where=sa.text("active")),
    )

    # audit_log
    op.create_table(
        "audit_log",
        sa.Column("id", sa.BigInteger, primary_key=True),
        sa.Column("actor_id", sa.BigInteger, sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("actor_ip", sa.Text),
        sa.Column("action", sa.Text, nullable=False),
        sa.Column("target", sa.Text),
        sa.Column("detail", sa.Text, nullable=False, server_default="{}"),
        sa.Column("created_at", sa.DateTime(timezone=True),
                  server_default=sa.func.now(), nullable=False),
        sa.Index("ix_audit_created", "created_at"),
    )


def downgrade() -> None:
    op.drop_table("audit_log")
    op.drop_table("bans")
    op.drop_table("moderator_actions")
    op.drop_table("suggested_edits")
    op.drop_table("pages")
    op.drop_table("user_roles")
    op.drop_table("roles")
    op.drop_table("users")