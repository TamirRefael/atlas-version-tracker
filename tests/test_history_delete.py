from __future__ import annotations

from datetime import datetime, time, timezone

from sqlalchemy import func, select

from Backend.database import get_session
from Backend.models import VersionCheckRun, VersionHistory
from Backend.services.timezone_service import ISRAEL_TZ

from tests.base import AtlasTestCase


class HistoryDeleteTestCase(AtlasTestCase):
    def _israel_noon_utc(self, day: str) -> datetime:
        """A UTC instant at noon Israel time on the given YYYY-MM-DD day."""
        return (
            datetime.combine(
                datetime.fromisoformat(day).date(), time(12, 0)
            )
            .replace(tzinfo=ISRAEL_TZ)
            .astimezone(timezone.utc)
        )

    def _seed_history(self) -> tuple[int, int]:
        """Two systems, each with one history row on 3 fixed Israel days."""
        self.login()
        system_a, _ = self.create_local_system("מערכת A")
        system_b, _ = self.create_local_system("מערכת B")
        with self.app.app_context():
            db = get_session()
            run = VersionCheckRun(status="success", initiated_by="admin")
            db.add(run)
            db.flush()
            for system_id, name in ((system_a, "מערכת A"), (system_b, "מערכת B")):
                for day in ("2026-01-10", "2026-02-15", "2026-03-20"):
                    db.add(VersionHistory(
                        system_id=system_id,
                        execution_id=run.id,
                        previous_version="1.0.0",
                        new_version="1.1.0",
                        status="success",
                        checked_at=self._israel_noon_utc(day),
                        system_name_snapshot=name,
                        subsystem_snapshot="שרת 01",
                        connection_type_snapshot="LOCAL_FOLDER_VERSION",
                    ))
            db.commit()
        return system_a, system_b

    def _history_count(self) -> int:
        with self.app.app_context():
            return get_session().scalar(
                select(func.count()).select_from(VersionHistory)
            )

    def test_delete_requires_admin(self):
        self._seed_history()
        # Drop the admin session used only to seed the fixtures.
        self.client.post("/api/admin/logout")
        response = self.client.delete(
            "/api/history",
            json={"from_date": "2026-01-01", "to_date": "2026-12-31"},
        )
        self.assertEqual(response.status_code, 401)
        self.assertEqual(self._history_count(), 6)

    def test_delete_date_range_removes_only_rows_in_range(self):
        self._seed_history()
        self.login()
        response = self.client.delete(
            "/api/history",
            json={"from_date": "2026-02-01", "to_date": "2026-02-28"},
        )
        self.assertEqual(response.status_code, 200)
        # One February row per system was removed.
        self.assertEqual(response.get_json()["deleted"], 2)
        self.assertEqual(self._history_count(), 4)

    def test_delete_scoped_to_single_system(self):
        system_a, _system_b = self._seed_history()
        self.login()
        response = self.client.delete(
            "/api/history",
            json={
                "from_date": "2026-01-01",
                "to_date": "2026-12-31",
                "system_id": system_a,
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json()["deleted"], 3)
        # System B's three rows remain untouched.
        with self.app.app_context():
            remaining = get_session().scalars(
                select(VersionHistory.system_id)
            ).all()
        self.assertTrue(remaining)
        self.assertTrue(all(sid != system_a for sid in remaining))

    def test_delete_rejects_missing_or_invalid_dates(self):
        self.login()
        self.assertEqual(
            self.client.delete("/api/history", json={}).status_code, 400
        )
        self.assertEqual(
            self.client.delete(
                "/api/history",
                json={"from_date": "not-a-date", "to_date": "2026-01-01"},
            ).status_code,
            400,
        )
        self.assertEqual(
            self.client.delete(
                "/api/history",
                json={"from_date": "2026-05-01", "to_date": "2026-04-01"},
            ).status_code,
            400,
        )

    def test_delete_endpoint_boundaries_are_inclusive_israel_days(self):
        self._seed_history()
        self.login()
        # A single-day range on an exact seeded day deletes that day's rows.
        response = self.client.delete(
            "/api/history",
            json={"from_date": "2026-03-20", "to_date": "2026-03-20"},
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json()["deleted"], 2)
        self.assertEqual(self._history_count(), 4)
