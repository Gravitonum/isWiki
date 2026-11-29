# alembic/versions/0005_audit_hash_chain.py — tamper-evident audit logs
"""audit hash chain (audit_log, moderator_actions)

Revision ID: 0005_audit_hash_chain
Revises: 0004_page_is_draft
Create Date: 2026-11-29

Каждая вставка получает prev_hash/entry_hash (SHA-256 от prev_hash + канонического
JSON строки). Цепочка позволяет выявить изменение, удаление или переупорядочивание
записей. Реализовано на уровне БД (триггер), поэтому покрывает и API, и воркер.
"""
from alembic import op

revision = "0005_audit_hash_chain"
down_revision = "0004_page_is_draft"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS pgcrypto")

    for table in ("audit_log", "moderator_actions"):
        op.execute(f"ALTER TABLE {table} ADD COLUMN IF NOT EXISTS prev_hash TEXT")
        op.execute(f"ALTER TABLE {table} ADD COLUMN IF NOT EXISTS entry_hash TEXT")

    # Триггер: вычисляет prev_hash/entry_hash перед вставкой.
    op.execute("""
        CREATE OR REPLACE FUNCTION iswiki_audit_before_insert()
        RETURNS trigger AS $$
        DECLARE
            last_hash text;
            canon text;
        BEGIN
            -- сериализуем вставки в пределах таблицы, чтобы не получить вилку
            PERFORM pg_advisory_xact_lock(hashtext(TG_TABLE_NAME)::bigint);
            EXECUTE format(
                'SELECT entry_hash FROM %I ORDER BY id DESC LIMIT 1', TG_TABLE_NAME
            ) INTO last_hash;
            canon := (to_jsonb(NEW) - 'prev_hash' - 'entry_hash')::text;
            NEW.prev_hash := last_hash;
            NEW.entry_hash := encode(
                digest(convert_to(coalesce(last_hash, '') || canon, 'UTF8'), 'sha256'),
                'hex'
            );
            RETURN NEW;
        END;
        $$ LANGUAGE plpgsql;
    """)

    for table in ("audit_log", "moderator_actions"):
        op.execute(f"DROP TRIGGER IF EXISTS trg_{table}_hash_chain ON {table}")
        op.execute(f"""
            CREATE TRIGGER trg_{table}_hash_chain
            BEFORE INSERT ON {table}
            FOR EACH ROW EXECUTE FUNCTION iswiki_audit_before_insert()
        """)

    # Верификатор: пересчитывает цепочку и возвращает первую сломанную запись.
    op.execute("""
        CREATE OR REPLACE FUNCTION iswiki_verify_audit_chain(tbl regclass)
        RETURNS jsonb AS $$
        DECLARE
            r record;
            prev text := NULL;
            canon text;
            expected text;
            legacy int := 0;
            n int := 0;
        BEGIN
            FOR r IN EXECUTE format('SELECT * FROM %s ORDER BY id', tbl) LOOP
                n := n + 1;
                IF r.entry_hash IS NULL THEN
                    legacy := legacy + 1;
                    CONTINUE;
                END IF;
                canon := (row_to_json(r)::jsonb - 'prev_hash' - 'entry_hash')::text;
                expected := encode(
                    digest(convert_to(coalesce(r.prev_hash, '') || canon, 'UTF8'), 'sha256'),
                    'hex'
                );
                IF expected <> r.entry_hash
                   OR coalesce(r.prev_hash, '') <> coalesce(prev, '') THEN
                    RETURN jsonb_build_object(
                        'ok', false, 'table', tbl::text, 'rows', n,
                        'broken_at', r.id, 'legacy_unverifiable', legacy
                    );
                END IF;
                prev := r.entry_hash;
            END LOOP;
            RETURN jsonb_build_object(
                'ok', true, 'table', tbl::text, 'rows', n,
                'legacy_unverifiable', legacy
            );
        END;
        $$ LANGUAGE plpgsql;
    """)


def downgrade() -> None:
    for table in ("audit_log", "moderator_actions"):
        op.execute(f"DROP TRIGGER IF EXISTS trg_{table}_hash_chain ON {table}")
    op.execute("DROP FUNCTION IF EXISTS iswiki_verify_audit_chain(regclass)")
    op.execute("DROP FUNCTION IF EXISTS iswiki_audit_before_insert()")
    for table in ("audit_log", "moderator_actions"):
        op.execute(f"ALTER TABLE {table} DROP COLUMN IF EXISTS entry_hash")
        op.execute(f"ALTER TABLE {table} DROP COLUMN IF EXISTS prev_hash")