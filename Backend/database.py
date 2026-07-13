from __future__ import annotations

import logging
from pathlib import Path

from flask import Flask, g
from sqlalchemy import create_engine, event, inspect, text
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import DeclarativeBase, scoped_session, sessionmaker

logger = logging.getLogger("atlas.database")

MIGRATIONS_DIR = Path(__file__).resolve().parent.parent / "migrations"


class Base(DeclarativeBase):
    pass


engine = None
SessionLocal = scoped_session(sessionmaker(autoflush=False, expire_on_commit=False))


def init_database(app: Flask) -> None:
    global engine
    if engine is not None:
        SessionLocal.remove()
        engine.dispose()
    database_path = app.config["DATABASE_PATH"]
    database_path.parent.mkdir(parents=True, exist_ok=True)
    engine = create_engine(
        f"sqlite:///{database_path.as_posix()}",
        connect_args={"check_same_thread": False, "timeout": 15},
    )

    @event.listens_for(engine, "connect")
    def configure_sqlite_connection(dbapi_connection, _connection_record):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        # WAL lets concurrent check requests read while another commits,
        # avoiding "database is locked" errors on the threaded server.
        cursor.execute("PRAGMA journal_mode=WAL")
        cursor.execute("PRAGMA synchronous=NORMAL")
        cursor.execute("PRAGMA busy_timeout=15000")
        cursor.close()

    SessionLocal.configure(bind=engine)

    from Backend import models  # noqa: F401

    fresh_database = "systems" not in set(inspect(engine).get_table_names())
    Base.metadata.create_all(bind=engine)
    apply_migrations(fresh_database)
    validate_database_schema()
    close_orphaned_runs()
    app.teardown_appcontext(close_session)


def validate_database_schema() -> None:
    """Fail clearly when a pre-finalization development DB needs an explicit reset."""
    if engine is None:
        return
    inspector = inspect(engine)
    required_tables = {
        "systems", "processes", "process_systems", "version_history",
        "version_check_runs", "process_pod_selections", "pod_version_states",
    }
    required_columns = {
        "systems": {
            "description", "manual_version", "port", "ssl_verify",
        },
        "processes": {"description", "is_active", "last_run_at"},
        "process_systems": {"display_order"},
        "version_history": {
            "execution_id", "system_name_snapshot", "subsystem_snapshot",
            "connection_type_snapshot", "duration_ms", "pod_name",
        },
        "version_check_runs": {
            "process_id", "started_at", "finished_at", "status",
            "initiated_by", "notes",
        },
        "process_pod_selections": {"process_id", "system_id", "pod_name"},
        "pod_version_states": {
            "system_id", "pod_name", "version", "status", "message",
            "is_changed", "last_checked_at",
        },
    }
    tables = set(inspector.get_table_names())
    columns_by_table = {
        table: {
            column["name"]: column
            for column in inspector.get_columns(table)
        }
        for table in required_tables
        if table in tables
    }
    system_columns = columns_by_table.get("systems", {})
    optional_columns = {
        "host", "url", "local_path", "namespace", "username", "password",
        "token", "command", "parser_type", "manual_version", "latest_version",
        "last_checked_at",
    }
    invalid_nullability = any(
        not system_columns.get(name, {}).get("nullable", False)
        for name in optional_columns
    )
    if (
        not required_tables.issubset(tables)
        or any(
            not names.issubset(columns_by_table.get(table, {}))
            for table, names in required_columns.items()
        )
        or invalid_nullability
    ):
        raise RuntimeError(
            "סכמת מסד הנתונים אינה תואמת לגרסת האפליקציה. "
            "יש לגבות את הקובץ instance\\app.db ולהסירו כדי שייווצר מסד חדש "
            "(בסביבת פיתוח ניתן להריץ tools\\reset_dev_db.ps1)."
        )


def close_orphaned_runs() -> None:
    """Finalize runs left as "running" by a crash or an abandoned browser tab.

    Run state lives only in the in-process coordinator, so at startup any
    "running" row is guaranteed to be an orphan.
    """
    if engine is None:
        return
    from Backend.models import VersionCheckRun
    from Backend.services.timezone_service import utc_now

    session = SessionLocal()
    try:
        orphans = (
            session.query(VersionCheckRun)
            .filter(VersionCheckRun.status == "running")
            .all()
        )
        for run in orphans:
            run.status = "failed"
            run.finished_at = utc_now()
            note = "הריצה נקטעה ולא הושלמה"
            run.notes = f"{run.notes} | {note}" if run.notes else note
        if orphans:
            session.commit()
    finally:
        session.close()
        SessionLocal.remove()


def apply_migrations(fresh_database: bool) -> None:
    """Apply pending migrations/*.sql in filename order.

    Applied migrations are tracked in schema_migrations, so upgrading a
    production database is: replace the code, start the app. A freshly
    created database already has the final schema from create_all, so its
    migrations are only stamped as applied, never executed.
    """
    if engine is None:
        return
    migration_files = (
        sorted(MIGRATIONS_DIR.glob("*.sql"))
        if MIGRATIONS_DIR.is_dir()
        else []
    )
    with engine.begin() as connection:
        connection.execute(text(
            "CREATE TABLE IF NOT EXISTS schema_migrations ("
            "filename VARCHAR(255) PRIMARY KEY, "
            "applied_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP)"
        ))
        applied = {
            row[0]
            for row in connection.execute(
                text("SELECT filename FROM schema_migrations")
            )
        }
        pending = [
            path for path in migration_files if path.name not in applied
        ]
        if fresh_database:
            # create_all already produced the final schema; stamp everything
            # in this transaction without executing any migration.
            for path in pending:
                _mark_migration_applied(connection, path.name)
            return
    if not pending:
        return
    for path in pending:
        try:
            with engine.begin() as connection:
                for statement in _split_sql_statements(
                    path.read_text(encoding="utf-8")
                ):
                    connection.execute(text(statement))
                _mark_migration_applied(connection, path.name)
            logger.info("הוחל עדכון סכמה: %s", path.name)
        except OperationalError as exc:
            message = str(exc).lower()
            # A database whose schema already matches (column added by an
            # older ad-hoc updater or a manual run) is converged, not broken.
            if "duplicate column" in message or "already exists" in message:
                with engine.begin() as connection:
                    _mark_migration_applied(connection, path.name)
                logger.info("עדכון הסכמה %s כבר הוחל בעבר", path.name)
            else:
                raise


def _mark_migration_applied(connection, filename: str) -> None:
    connection.execute(
        text(
            "INSERT OR IGNORE INTO schema_migrations (filename) "
            "VALUES (:filename)"
        ),
        {"filename": filename},
    )


def _split_sql_statements(sql: str) -> list[str]:
    """Split a migration file into executable statements.

    Comment lines are stripped first, then the remaining code is split on
    ";". Splitting on ";" before removing comments would misfire on a
    semicolon inside a comment's prose (e.g. "retired; the column is
    unused") and cut a statement in half. Good enough for the additive
    statements used here (no triggers or string literals containing
    semicolons).
    """
    code_lines = [
        line for line in sql.splitlines()
        if line.strip() and not line.strip().startswith("--")
    ]
    code = "\n".join(code_lines)
    return [
        statement.strip()
        for statement in code.split(";")
        if statement.strip()
    ]


def get_session():
    if "db_session" not in g:
        g.db_session = SessionLocal()
    return g.db_session


def close_session(_exception=None) -> None:
    session = g.pop("db_session", None)
    if session is not None:
        session.close()
    SessionLocal.remove()
