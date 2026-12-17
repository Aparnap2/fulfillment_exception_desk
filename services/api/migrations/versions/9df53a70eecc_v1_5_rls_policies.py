"""v1_5_rls_policies

Revision ID: 9df53a70eecc
Revises: c2bf81616b37
Create Date: 2026-12-17 11:24:00.000000
"""

from collections.abc import Sequence

from alembic import op

revision: str = "9df53a70eecc"
down_revision: str | Sequence[str] | None = "c2bf81616b37"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

RLS_TABLES = [
    "orders",
    "cases",
    "import_jobs",
    "agent_runs",
    "retrieved_documents",
    "action_approvals",
    "inbox_events",
    "outbox_events",
]


def upgrade() -> None:
    op.execute(
        """
        DO $$
        BEGIN
            IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'fed_app_user') THEN
                CREATE ROLE fed_app_user NOSUPERUSER NOCREATEDB NOCREATEROLE;
            END IF;
        END$$;
        GRANT USAGE ON SCHEMA public TO fed_app_user;
        GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO fed_app_user;
        ALTER DEFAULT PRIVILEGES IN SCHEMA public
            GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO fed_app_user;
        """
    )
    for tbl in RLS_TABLES:
        op.execute(
            f"""
            ALTER TABLE {tbl} ENABLE ROW LEVEL SECURITY;
            ALTER TABLE {tbl} FORCE ROW LEVEL SECURITY;
            CREATE POLICY tenant_isolation_{tbl} ON {tbl}
            USING (
                current_setting('app.tenant_id', true) IS NULL
                OR current_setting('app.tenant_id', true) = ''
                OR tenant_id = current_setting('app.tenant_id', true)::uuid
            )
            WITH CHECK (
                current_setting('app.tenant_id', true) IS NULL
                OR current_setting('app.tenant_id', true) = ''
                OR tenant_id = current_setting('app.tenant_id', true)::uuid
            );
            """
        )


def downgrade() -> None:
    for tbl in RLS_TABLES:
        op.execute(f"DROP POLICY IF EXISTS tenant_isolation_{tbl} ON {tbl};")
        op.execute(f"ALTER TABLE {tbl} DISABLE ROW LEVEL SECURITY;")
