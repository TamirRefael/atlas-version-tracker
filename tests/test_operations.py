from __future__ import annotations

import sqlite3
import tempfile
import unittest
from pathlib import Path

from Backend import database
from Backend.app import create_app
from Backend.config import Config
from Backend.database import SessionLocal
from Backend.models import System, VersionCheckRun
from Backend.services.auto_check_service import AutoCheckScheduler
from Backend.services.backup_service import BackupScheduler, backup_database


class BackupServiceTestCase(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.temp_dir.name) / "app.db"
        connection = sqlite3.connect(self.db_path)
        connection.execute("CREATE TABLE sample (id INTEGER PRIMARY KEY)")
        connection.execute("INSERT INTO sample VALUES (1)")
        connection.commit()
        connection.close()

    def tearDown(self):
        self.temp_dir.cleanup()

    def test_backup_creates_consistent_copy(self):
        backup_path = backup_database(self.db_path, keep=5)
        self.assertIsNotNone(backup_path)
        self.assertTrue(backup_path.is_file())
        connection = sqlite3.connect(backup_path)
        rows = connection.execute("SELECT COUNT(*) FROM sample").fetchone()
        connection.close()
        self.assertEqual(rows[0], 1)

    def test_backup_disabled_when_keep_is_zero(self):
        self.assertIsNone(backup_database(self.db_path, keep=0))
        self.assertFalse((self.db_path.parent / "backups").exists())

    def test_backup_skips_missing_database(self):
        missing = self.db_path.parent / "missing.db"
        self.assertIsNone(backup_database(missing, keep=5))

    def test_backup_honors_custom_destination_directory(self):
        custom_dir = Path(self.temp_dir.name) / "other-drive"
        backup_path = backup_database(self.db_path, keep=5, backups_dir=custom_dir)
        self.assertIsNotNone(backup_path)
        self.assertEqual(backup_path.parent, custom_dir)
        self.assertFalse((self.db_path.parent / "backups").exists())

    def test_backup_scheduler_disabled_without_interval_or_keep(self):
        disabled_interval = BackupScheduler(self.db_path, keep=5, interval_hours=0)
        disabled_interval.start()
        self.assertIsNone(disabled_interval._thread)
        disabled_keep = BackupScheduler(self.db_path, keep=0, interval_hours=24)
        disabled_keep.start()
        self.assertIsNone(disabled_keep._thread)

    def test_old_backups_are_pruned(self):
        backups_dir = self.db_path.parent / "backups"
        backups_dir.mkdir()
        for stamp in ("20240101_000001", "20240101_000002", "20240101_000003"):
            (backups_dir / f"app_{stamp}.db").write_bytes(b"old")
        backup_path = backup_database(self.db_path, keep=2)
        remaining = sorted(path.name for path in backups_dir.glob("app_*.db"))
        self.assertEqual(len(remaining), 2)
        self.assertIn(backup_path.name, remaining)


class AutoCheckSchedulerTestCase(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        root = Path(self.temp_dir.name)

        class TestConfig(Config):
            TESTING = True
            DATABASE_PATH = root / "test.db"
            ENCRYPTION_KEY = ""
            ADMIN_PASSWORD = "test-password"

        self.app = create_app(TestConfig)

    def tearDown(self):
        SessionLocal.remove()
        if database.engine is not None:
            database.engine.dispose()
        self.temp_dir.cleanup()

    def test_disabled_scheduler_never_starts_a_thread(self):
        scheduler = AutoCheckScheduler(self.app.config, 0)
        scheduler.start()
        self.assertIsNone(scheduler._thread)

    def test_run_once_with_no_systems_checks_nothing(self):
        scheduler = AutoCheckScheduler(self.app.config, 60)
        self.assertEqual(scheduler.run_once(), 0)

    def test_run_once_checks_active_systems_and_records_run(self):
        session = SessionLocal()
        try:
            session.add(System(
                system_name="ManualSystem",
                subsystem_name="main",
                connection_type="MANUAL_VERSION",
                manual_version="1.2.3",
            ))
            session.commit()
        finally:
            session.close()
            SessionLocal.remove()

        scheduler = AutoCheckScheduler(self.app.config, 60)
        self.assertEqual(scheduler.run_once(), 1)

        session = SessionLocal()
        try:
            runs = session.query(VersionCheckRun).all()
            self.assertTrue(
                any(run.initiated_by == "auto" for run in runs)
            )
            system = session.query(System).first()
            self.assertEqual(system.latest_version, "1.2.3")
        finally:
            session.close()
            SessionLocal.remove()


if __name__ == "__main__":
    unittest.main()
