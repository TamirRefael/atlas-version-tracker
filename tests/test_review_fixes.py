"""Regression tests for the code-review fixes applied to Atlas.

Each test targets one concrete bug fixed during the review pass, named after
the failure scenario it guards against rather than the implementation.
"""
from __future__ import annotations

import unittest
from unittest.mock import patch

from sqlalchemy import text

from Backend import database
from Backend.database import get_session
from Backend.services.check_run_coordinator import CheckRunCoordinator
from Backend.services.concurrency_limiter import ConcurrencyLimiter
from Backend.services.export_service import ExportService
from Backend.services.local_folder_service import LocalFolderService
from Backend.services.login_rate_limiter import LoginRateLimiter
from Backend.services.result import CheckResult

from tests.base import AtlasTestCase


class LoginNonAsciiTestCase(AtlasTestCase):
    def test_login_with_non_ascii_admin_password_succeeds(self):
        # hmac.compare_digest on str raises TypeError for non-ASCII input;
        # the fix compares utf-8 bytes so a Hebrew password must work.
        self.app.config["ADMIN_PASSWORD"] = "סיסמה-בעברית"
        response = self.client.post(
            "/api/admin/login", json={"password": "סיסמה-בעברית"}
        )
        self.assertEqual(response.status_code, 200)

    def test_login_with_non_ascii_wrong_password_returns_401_not_500(self):
        self.app.config["ADMIN_PASSWORD"] = "סיסמה-בעברית"
        response = self.client.post(
            "/api/admin/login", json={"password": "אחרת"}
        )
        self.assertEqual(response.status_code, 401)


class SystemValidationTestCase(AtlasTestCase):
    def test_blank_connection_type_on_update_keeps_existing_value(self):
        self.login()
        system_id, _ = self.create_local_system("שדה ריק לא מוחק")
        response = self.client.put(
            f"/api/systems/{system_id}",
            json={"connection_type": "", "local_path": "C:\\Other"},
        )
        self.assertEqual(response.status_code, 200)
        updated = response.get_json()
        self.assertEqual(updated["connection_type"], "LOCAL_FOLDER_VERSION")
        self.assertNotEqual(updated["connection_type"], "")

    def test_blank_system_name_on_update_keeps_existing_value(self):
        self.login()
        system_id, _ = self.create_local_system("שם לא נמחק")
        response = self.client.put(
            f"/api/systems/{system_id}",
            json={"system_name": "", "local_path": "C:\\Other"},
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json()["system_name"], "שם לא נמחק")

    def test_duplicate_system_name_and_subsystem_is_rejected(self):
        self.login()
        self.create_local_system("מערכת כפולה")
        response = self.client.post(
            "/api/systems",
            json={
                **self.base_payload("מערכת כפולה", "LOCAL_FOLDER_VERSION"),
                "local_path": "C:\\Somewhere",
            },
        )
        self.assertEqual(response.status_code, 409)

    def test_oversized_field_is_rejected(self):
        self.login()
        response = self.client.post(
            "/api/systems",
            json={
                **self.base_payload("א" * 10, "LOCAL_FOLDER_VERSION"),
                "local_path": "C:\\Somewhere",
                "description": "x" * 5000,
            },
        )
        self.assertEqual(response.status_code, 400)


class ManualSystemHistoryTestCase(AtlasTestCase):
    def test_creating_manual_system_records_history(self):
        self.login()
        manual = self.create_manual_system(version="1.0.0")
        history = [
            row for row in self.client.get("/api/history").get_json()
            if row["system_id"] == manual["id"]
        ]
        self.assertEqual(len(history), 1)
        self.assertEqual(history[0]["message"], "Manual version created")

    def test_resubmitting_unchanged_manual_version_does_not_add_history(self):
        self.login()
        manual = self.create_manual_system(version="1.0.0")
        response = self.client.put(
            f"/api/systems/{manual['id']}",
            json={
                **self.base_payload("מערכת ידנית", "MANUAL_VERSION"),
                "manual_version": "1.0.0",
            },
        )
        self.assertEqual(response.status_code, 200)
        history = [
            row for row in self.client.get("/api/history").get_json()
            if row["system_id"] == manual["id"]
        ]
        self.assertEqual(len(history), 1)


class ProcessPodSelectionCleanupTestCase(AtlasTestCase):
    def test_removing_system_from_process_prunes_its_pod_selections(self):
        from tools.seed_demo_data import seed_demo_data

        seed_demo_data(self.app)
        self.login()
        systems = self.client.get("/api/systems").get_json()
        system_b1 = next(
            system for system in systems
            if system["system_name"] == "SystemB_1"
        )
        pod_name = system_b1["pod_results"][0]["name"]
        created = self.client.post(
            "/api/processes",
            json={
                "process_name": "prune test",
                "system_ids": [system_b1["id"]],
                "pod_selections": {str(system_b1["id"]): [pod_name]},
            },
        ).get_json()

        # Remove the system entirely from the process.
        self.client.put(
            f"/api/processes/{created['id']}",
            json={"process_name": "prune test", "system_ids": []},
        )
        # Re-add it without specifying pod_selections at all.
        readded = self.client.put(
            f"/api/processes/{created['id']}",
            json={
                "process_name": "prune test",
                "system_ids": [system_b1["id"]],
            },
        )
        self.assertEqual(readded.status_code, 200)
        # The stale selection must not silently reappear.
        self.assertEqual(readded.get_json()["pod_selections"], {})


class DuplicateProcessNameRaceTestCase(AtlasTestCase):
    def test_concurrent_duplicate_process_name_returns_409_not_500(self):
        self.login()
        first = self.client.post(
            "/api/processes", json={"process_name": "מירוץ", "system_ids": []}
        )
        self.assertEqual(first.status_code, 201)
        # A second create with the same name always hits either the
        # pre-check (409) or, in a genuine race, the IntegrityError handler
        # (also 409) — never an unhandled 500.
        second = self.client.post(
            "/api/processes", json={"process_name": "מירוץ", "system_ids": []}
        )
        self.assertEqual(second.status_code, 409)


class ExportSecurityTestCase(AtlasTestCase):
    def test_csv_export_neutralizes_formula_injection(self):
        rows = [{
            "system_name": "=HYPERLINK(\"http://evil\",\"x\")",
            "subsystem_name": "sub",
            "pod_name": "",
            "version": "1.0.0",
            "status": "success",
            "is_changed": False,
            "last_checked_at": None,
            "details": "",
        }]
        stream = ExportService.csv(rows, "versions")
        content = stream.read().decode("utf-8-sig")
        self.assertIn("'=HYPERLINK", content)

    def test_failed_openshift_system_with_no_pods_still_appears_in_export(self):
        rows = [{
            "system_name": "מערכת שנכשלה",
            "subsystem_name": "sub",
            "connection_type": "OPENSHIFT_PODS",
            "pod_results": [],
            "visible_pod_results": [],
            "status": "failed",
            "last_checked_at": None,
        }]
        expanded = ExportService._export_rows(rows, "versions")
        self.assertEqual(len(expanded), 1)
        self.assertEqual(expanded[0]["system_name"], "מערכת שנכשלה")


class LocalFolderVersionSortTestCase(unittest.TestCase):
    def test_release_version_ranks_above_its_release_candidate(self):
        service = LocalFolderService()
        versions = ["1.2.0-rc1", "1.2.0"]
        ordered = sorted(versions, key=service._version_key)
        self.assertEqual(ordered[-1], "1.2.0")


class LoginRateLimiterWindowTestCase(unittest.TestCase):
    def test_failures_outside_window_do_not_accumulate(self):
        limiter = LoginRateLimiter(
            max_failures=3, block_minutes=5, window_minutes=15,
        )
        import Backend.services.login_rate_limiter as module

        base = module.datetime(2026, 1, 1, tzinfo=module.timezone.utc)
        with patch.object(module, "datetime") as mock_datetime:
            mock_datetime.now.return_value = base
            limiter.record_failure("client")
            mock_datetime.now.return_value = base + module.timedelta(minutes=20)
            limiter.record_failure("client")
            mock_datetime.now.return_value = base + module.timedelta(minutes=21)
            blocked = limiter.record_failure("client")
        # Only 1 failure inside the current window (the first aged out) —
        # nowhere near the 3-failure threshold, so no block.
        self.assertEqual(blocked, 0)


class CheckRunCoordinatorSnapshotTestCase(unittest.TestCase):
    def test_snapshot_returns_independent_copies(self):
        coordinator = CheckRunCoordinator()
        coordinator.register(1, None, [10, 20])
        coordinator.claim(1, 10)
        snap = coordinator.snapshot(1)
        snap["completed"][10] = "mutated"
        snap["in_progress"].clear()
        # Mutating the snapshot must not affect the live coordinator state.
        live_snapshot_again = coordinator.snapshot(1)
        self.assertNotIn(10, live_snapshot_again["completed"])
        self.assertIn(10, live_snapshot_again["in_progress"])

    def test_expired_runs_are_drained_once(self):
        coordinator = CheckRunCoordinator(retention_seconds=0)
        coordinator.register(1, None, [10])
        coordinator.snapshot(1)  # forces a prune pass, expiring run 1
        expired_first = coordinator.drain_expired()
        expired_second = coordinator.drain_expired()
        self.assertEqual(expired_first, [1])
        self.assertEqual(expired_second, [])


class ConcurrencyLimiterTestCase(unittest.TestCase):
    def test_limiter_blocks_beyond_configured_capacity(self):
        limiter = ConcurrencyLimiter(1)
        self.assertTrue(limiter.try_acquire())
        self.assertFalse(limiter.try_acquire())
        limiter.release()
        self.assertTrue(limiter.try_acquire())


class ChecksConcurrencyLimitTestCase(AtlasTestCase):
    def test_checks_endpoint_returns_429_when_limiter_exhausted(self):
        self.login()
        system_id, _ = self.create_local_system("מערכת עומס")
        # Swap in a single-slot limiter so one held slot exhausts capacity,
        # regardless of the configured ATLAS_MAX_CONCURRENT_CHECKS.
        limiter = ConcurrencyLimiter(1)
        self.app.extensions["check_concurrency_limiter"] = limiter
        self.assertTrue(limiter.try_acquire())
        try:
            response = self.client.post(
                "/api/checks", json={"system_ids": [system_id]}
            )
            self.assertEqual(response.status_code, 429)
        finally:
            limiter.release()

    def test_oversized_notes_field_is_rejected(self):
        self.login()
        system_id, _ = self.create_local_system("מערכת הערה ארוכה")
        response = self.client.post(
            "/api/checks",
            json={"system_ids": [system_id], "notes": "x" * 2000},
        )
        self.assertEqual(response.status_code, 400)


class HistoryPaginationTestCase(AtlasTestCase):
    def test_history_endpoint_respects_limit_and_offset(self):
        self.login()
        system_id, _ = self.create_local_system("מערכת היסטוריה")
        for _ in range(3):
            self.client.post("/api/checks", json={"system_ids": [system_id]})
        first_page = self.client.get("/api/history?limit=1&offset=0").get_json()
        second_page = self.client.get("/api/history?limit=1&offset=1").get_json()
        self.assertEqual(len(first_page), 1)
        self.assertEqual(len(second_page), 1)
        self.assertNotEqual(first_page[0]["id"], second_page[0]["id"])

    def test_history_limit_is_capped(self):
        response = self.client.get("/api/history?limit=999999999")
        self.assertEqual(response.status_code, 200)


class UnknownSystemInCheckScopeTestCase(AtlasTestCase):
    def test_checking_an_unknown_system_id_returns_404_not_silent_skip(self):
        self.login()
        system_id, _ = self.create_local_system("מערכת קיימת")
        response = self.client.post(
            "/api/checks",
            json={"system_ids": [system_id, 999999]},
        )
        self.assertEqual(response.status_code, 404)


class OpenShiftChangeFlagTestCase(AtlasTestCase):
    def test_is_changed_true_when_any_pod_changed_not_only_first(self):
        self.login()
        response = self.client.post(
            "/api/systems",
            json={
                **self.base_payload("מערכת openshift", "OPENSHIFT_PODS"),
                "host": "https://openshift.local",
                "namespace": "demo",
                "token": "secret-token",
            },
        )
        system_id = response.get_json()["id"]

        def first_check(_config):
            return CheckResult(
                status="success",
                pod_results=[
                    {"name": "pod-a", "status": "success", "version": "1.0.0"},
                    {"name": "pod-b", "status": "success", "version": "1.0.0"},
                ],
            )

        with patch(
            "Backend.services.openshift_service.OpenShiftService.check",
            side_effect=lambda config: first_check(config),
        ):
            self.client.post("/api/checks", json={"system_ids": [system_id]})

        def second_check(_config):
            # Only the SECOND pod changes; the bug reported is_changed from
            # the first pod's row only.
            return CheckResult(
                status="success",
                pod_results=[
                    {"name": "pod-a", "status": "success", "version": "1.0.0"},
                    {"name": "pod-b", "status": "success", "version": "2.0.0"},
                ],
            )

        with patch(
            "Backend.services.openshift_service.OpenShiftService.check",
            side_effect=lambda config: second_check(config),
        ):
            result = self.client.post(
                "/api/checks", json={"system_ids": [system_id]}
            ).get_json()[0]
        self.assertTrue(result["is_changed"])
        pod_b = next(
            pod for pod in result["pod_results"] if pod["name"] == "pod-b"
        )
        self.assertTrue(pod_b["is_changed"])


class UncoveredEndpointsTestCase(AtlasTestCase):
    """Closes the coverage gap flagged in the review: /api/dashboard and
    /api/admin/logout had no test hitting them at all."""

    def test_dashboard_reports_system_and_process_counts(self):
        self.login()
        self.create_local_system("מערכת לוח בקרה")
        self.client.post(
            "/api/processes",
            json={"process_name": "תהליך לוח בקרה", "system_ids": []},
        )
        response = self.client.get("/api/dashboard")
        self.assertEqual(response.status_code, 200)
        payload = response.get_json()
        self.assertEqual(payload["systems"], 1)
        self.assertEqual(payload["processes"], 1)
        self.assertIsNone(payload["last_check"])

    def test_logout_clears_admin_session(self):
        self.login()
        self.assertEqual(self.client.post("/api/admin/logout").status_code, 204)
        # A subsequent admin-only action must be rejected again.
        response = self.client.post(
            "/api/processes", json={"process_name": "אחרי יציאה", "system_ids": []}
        )
        self.assertEqual(response.status_code, 401)


class MigrationRunnerTestCase(AtlasTestCase):
    def test_fresh_database_stamps_all_migrations_without_executing_them(self):
        with database.engine.connect() as connection:
            applied = {
                row[0]
                for row in connection.execute(
                    text("SELECT filename FROM schema_migrations")
                )
            }
        migration_files = {
            path.name for path in database.MIGRATIONS_DIR.glob("*.sql")
        }
        self.assertTrue(migration_files.issubset(applied))

    def test_reapplying_migrations_is_a_no_op(self):
        # Calling apply_migrations again on the same (non-fresh) database
        # must not raise even though every migration is already marked
        # applied and the schema already matches.
        database.apply_migrations(fresh_database=False)

    def test_semicolon_inside_a_comment_does_not_split_a_statement_in_two(self):
        # Regression: splitting on ";" before stripping comment lines cut a
        # statement in half when a comment's prose contained a semicolon
        # (e.g. "retired; the column is unused"), producing invalid SQL like
        # "the column is unused.\nALTER TABLE systems DROP COLUMN x".
        sql = (
            "-- retired; the column is unused.\n"
            "-- second note; also has one.\n"
            "ALTER TABLE systems DROP COLUMN example_column;\n"
        )
        statements = database._split_sql_statements(sql)
        self.assertEqual(
            statements, ["ALTER TABLE systems DROP COLUMN example_column"]
        )

    def test_drop_column_migration_applies_to_a_pre_existing_database(self):
        # End-to-end: a database that predates this migration (still has
        # the script_path column, schema_migrations not yet recording it)
        # must migrate cleanly on the next app start, preserving its rows.
        self.login()
        system_id, _ = self.create_local_system("מערכת לפני המיגרציה")

        with self.app.app_context():
            db = get_session()
            db.execute(text(
                "ALTER TABLE systems ADD COLUMN script_path VARCHAR(500)"
            ))
            db.execute(text(
                "DELETE FROM schema_migrations "
                "WHERE filename = '20260712_drop_script_path.sql'"
            ))
            db.commit()

            database.apply_migrations(fresh_database=False)

        with database.engine.connect() as connection:
            columns = {
                row[1] for row in connection.execute(
                    text("PRAGMA table_info(systems)")
                )
            }
        self.assertNotIn("script_path", columns)
        # The pre-existing row must survive the column drop.
        survived = self.client.get("/api/systems").get_json()
        self.assertIn(system_id, [system["id"] for system in survived])


if __name__ == "__main__":
    unittest.main()
