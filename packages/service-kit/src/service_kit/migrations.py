import asyncio
import os

from alembic import context, op
from sqlalchemy import Connection
from sqlalchemy.ext.asyncio import create_async_engine

TENANT = "tenant_id = nullif(current_setting('app.tenant_id', true), '')::uuid"
CUSTOMER = "customer_id = nullif(current_setting('app.customer_id', true), '')::uuid"

PLATFORM_V1 = {
    "idempotency_key": """
      tenant_id uuid NOT NULL, actor_id uuid NOT NULL, route text NOT NULL, key text NOT NULL,
      body_hash text NOT NULL, response jsonb, created_at timestamptz NOT NULL DEFAULT now(),
      PRIMARY KEY (tenant_id, actor_id, route, key)
    """,
    "audit_log": """
      id uuid PRIMARY KEY, tenant_id uuid NOT NULL, actor_id uuid NOT NULL, action text NOT NULL,
      object_id uuid NOT NULL, correlation_id uuid NOT NULL,
      created_at timestamptz NOT NULL DEFAULT now()
    """,
    "outbox": """
      id uuid PRIMARY KEY, tenant_id uuid NOT NULL, topic text NOT NULL, payload jsonb NOT NULL,
      created_at timestamptz NOT NULL DEFAULT now(), published_at timestamptz
    """,
}


def create_table(name: str, columns: str, role: str, privileges: str) -> None:
    op.execute(f"CREATE TABLE {name} ({columns})")
    op.execute(f"ALTER TABLE {name} ENABLE ROW LEVEL SECURITY")
    op.execute(f"ALTER TABLE {name} FORCE ROW LEVEL SECURITY")
    op.execute(
        f"CREATE POLICY tenant_isolation ON {name} TO {role} USING ({TENANT}) WITH CHECK ({TENANT})"
    )
    op.execute(f"GRANT {privileges} ON {name} TO {role}")


def allow(name: str, table: str, role: str, privileges: str, rule: str) -> None:
    op.execute(f"CREATE POLICY {name} ON {table} TO {role} USING ({rule}) WITH CHECK ({rule})")
    op.execute(f"GRANT {privileges} ON {table} TO {role}")


def create_platform_v1(service: str) -> None:
    app, publisher, worker = f"{service}_app", f"{service}_publisher", f"{service}_worker"
    op.execute(f"GRANT USAGE ON SCHEMA public TO {app}, {service}_customer, {publisher}, {worker}")
    create_table("idempotency_key", PLATFORM_V1["idempotency_key"], app, "SELECT, INSERT, UPDATE")
    create_table("audit_log", PLATFORM_V1["audit_log"], app, "INSERT")
    create_table("outbox", PLATFORM_V1["outbox"], app, "INSERT")
    op.execute("CREATE INDEX outbox_pending_idx ON outbox (created_at) WHERE published_at IS NULL")
    allow("publisher_all", "outbox", publisher, "SELECT, UPDATE (published_at)", "true")
    allow("worker_insert", "outbox", worker, "INSERT", "true")
    allow("worker_purge", "idempotency_key", worker, "SELECT (created_at), DELETE", "true")
    op.execute(
        "CREATE TABLE inbox (consumer text NOT NULL, event_id uuid NOT NULL,"
        " processed_at timestamptz NOT NULL DEFAULT now(), PRIMARY KEY (consumer, event_id))"
    )
    op.execute(f"GRANT SELECT, INSERT ON inbox TO {app}")
    op.execute(
        "CREATE TABLE rate_limit (bucket text PRIMARY KEY, window_start bigint NOT NULL,"
        " hits integer NOT NULL)"
    )
    op.execute(f"GRANT SELECT, INSERT, UPDATE ON rate_limit TO {app}")


RETENTION_INDEXES = {
    "idempotency_key": ("idempotency_key_age_idx", "(created_at)"),
    "outbox": ("outbox_published_idx", "(published_at) WHERE published_at IS NOT NULL"),
    "rate_limit": ("rate_limit_window_idx", "(window_start)"),
    "inbox": ("inbox_age_idx", "(processed_at)"),
}
RETENTION_GRANTS = {
    "idempotency_key": "SELECT (tenant_id, actor_id, route, key, created_at), DELETE",
    "outbox": "SELECT (id, published_at), DELETE",
    "rate_limit": "SELECT, DELETE",
    "inbox": "SELECT, DELETE",
}


def enable_retention(role: str, with_inbox: bool = True) -> None:
    op.execute("ALTER TABLE rate_limit SET UNLOGGED")
    for table, (name, columns) in RETENTION_INDEXES.items():
        if table != "inbox" or with_inbox:
            op.execute(f"CREATE INDEX {name} ON {table} {columns}")
            op.execute(f"GRANT {RETENTION_GRANTS[table]} ON {table} TO {role}")
    published = "published_at IS NOT NULL"
    op.execute(f"CREATE POLICY retention_read ON outbox FOR SELECT TO {role} USING (true)")
    op.execute(f"CREATE POLICY retention_delete ON outbox FOR DELETE TO {role} USING ({published})")
    op.execute(
        "CREATE POLICY retention_guard ON outbox AS RESTRICTIVE FOR DELETE"
        f" TO {role} USING ({published})"
    )


def disable_retention(role: str, with_inbox: bool = True) -> None:
    for policy in ("retention_guard", "retention_delete", "retention_read"):
        op.execute(f"DROP POLICY {policy} ON outbox")
    op.execute(f"REVOKE SELECT (id, published_at), DELETE ON outbox FROM {role}")
    op.execute(f"REVOKE DELETE ON rate_limit FROM {role}")
    op.execute(f"REVOKE SELECT (tenant_id, actor_id, route, key) ON idempotency_key FROM {role}")
    if with_inbox:
        op.execute(f"REVOKE SELECT, DELETE ON inbox FROM {role}")
    for table, (name, _) in RETENTION_INDEXES.items():
        if table != "inbox" or with_inbox:
            op.execute(f"DROP INDEX {name}")
    op.execute("ALTER TABLE rate_limit SET LOGGED")


def _migrate(connection: Connection) -> None:
    context.configure(connection=connection, target_metadata=None)
    with context.begin_transaction():
        context.run_migrations()


async def _connect(url: str) -> None:
    engine = create_async_engine(url)
    async with engine.connect() as connection:
        await connection.run_sync(_migrate)
        await connection.commit()
    await engine.dispose()


def migrate(service: str) -> None:
    asyncio.run(_connect(os.environ[f"{service.upper()}_MIGRATION_DATABASE_URL"]))
