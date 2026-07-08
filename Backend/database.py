from __future__ import annotations

from flask import Flask, g
from sqlalchemy import create_engine, event, inspect, text
from sqlalchemy.orm import DeclarativeBase, scoped_session, sessionmaker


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

    Base.metadata.create_all(bind=engine)
    apply_compatible_schema_updates()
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
            "script_path", "description", "manual_version", "port", "ssl_verify",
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


def apply_compatible_schema_updates() -> None:
    if engine is None:
        return
    inspector = inspect(engine)
    tables = set(inspector.get_table_names())
    if "systems" in tables:
        system_columns = {
            column["name"]
            for column in inspector.get_columns("systems")
        }
        if "manual_version" not in system_columns:
            with engine.begin() as connection:
                connection.execute(
                    text(
                        "ALTER TABLE systems "
                        "ADD COLUMN manual_version VARCHAR(255)"
                    )
                )
    if "version_history" not in tables:
        return
    history_columns = {
        column["name"]
        for column in inspect(engine).get_columns("version_history")
    }
    if "pod_name" not in history_columns:
        with engine.begin() as connection:
            connection.execute(
                text("ALTER TABLE version_history ADD COLUMN pod_name VARCHAR(255)")
            )


def get_session():
    if "db_session" not in g:
        g.db_session = SessionLocal()
    return g.db_session


def close_session(_exception=None) -> None:
    session = g.pop("db_session", None)
    if session is not None:
        session.close()
    SessionLocal.remove()
