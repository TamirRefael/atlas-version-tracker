from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from cryptography.fernet import Fernet

from Backend import database
from Backend.app import create_app
from Backend.config import Config
from Backend.database import SessionLocal


TEST_ENCRYPTION_KEY = Fernet.generate_key().decode("ascii")


class AtlasTestCase(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        root = Path(self.temp_dir.name)

        class TestConfig(Config):
            TESTING = True
            SECRET_KEY = "test-key"
            ADMIN_PASSWORD = "test-password"
            ENCRYPTION_KEY = TEST_ENCRYPTION_KEY
            CHECK_CACHE_SECONDS = 20
            DATABASE_PATH = root / "test.db"
            EXPORTS_DIR = root / "exports"

        self.app = create_app(TestConfig)
        self.client = self.app.test_client()

    def tearDown(self):
        SessionLocal.remove()
        if database.engine is not None:
            database.engine.dispose()
        self.temp_dir.cleanup()

    def login(self):
        response = self.client.post(
            "/api/admin/login", json={"password": "test-password"}
        )
        self.assertEqual(response.status_code, 200)

    @staticmethod
    def base_payload(system_name: str, connection_type: str) -> dict:
        return {
            "system_name": system_name,
            "subsystem_name": "שרת 01",
            "connection_type": connection_type,
            "port": 22,
            "ssl_verify": True,
            "is_active": True,
        }

    def create_local_system(self, system_name: str = "מערכת בדיקה") -> tuple[int, Path]:
        version_root = Path(self.temp_dir.name) / system_name
        (version_root / "1.2.0").mkdir(parents=True, exist_ok=True)
        (version_root / "1.10.0").mkdir(exist_ok=True)
        payload = self.base_payload(system_name, "LOCAL_FOLDER_VERSION")
        payload["local_path"] = str(version_root)
        response = self.client.post("/api/systems", json=payload)
        self.assertEqual(response.status_code, 201)
        return response.get_json()["id"], version_root

    def create_manual_system(
        self,
        system_name: str = "מערכת ידנית",
        version: str = "1.0.0",
    ) -> dict:
        payload = {
            **self.base_payload(system_name, "MANUAL_VERSION"),
            "manual_version": version,
            "description": "מערכת מופרדת",
        }
        response = self.client.post("/api/systems", json=payload)
        self.assertEqual(response.status_code, 201)
        return response.get_json()
