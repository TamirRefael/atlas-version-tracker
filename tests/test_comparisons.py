import unittest
from datetime import date, datetime, timedelta, timezone
from io import BytesIO
from unittest.mock import patch

from openpyxl import load_workbook
from sqlalchemy import select

from Backend.database import get_session
from Backend.models import System, VersionCheckRun, VersionHistory
from Backend.services.openshift_service import OpenShiftService
from Backend.services.result import CheckResult
from tools.seed_demo_data import load_demo_pod_results, seed_demo_data

from tests.base import AtlasTestCase


class ComparisonsTestCase(AtlasTestCase):
    def test_comparison_run_start_reports_pod_counts(self):
        seed_demo_data(self.app)
        self.login()
        systems = self.client.get("/api/systems").get_json()
        system_b1 = next(
            system for system in systems
            if system["system_name"] == "SystemB_1"
        )
        pod_names = [pod["name"] for pod in system_b1["pod_results"]]
        started_response = self.client.post(
            "/api/version-comparison/runs",
            json={
                "mode": "systems",
                "selectedDate": date.today().isoformat(),
                "system_ids": [system_b1["id"]],
                "pod_selections": {str(system_b1["id"]): pod_names[:2]},
            },
        )
        self.assertEqual(started_response.status_code, 201)
        started = started_response.get_json()
        self.assertEqual(started["systems"][0]["id"], system_b1["id"])
        self.assertEqual(started["systems"][0]["pod_count"], 2)


    def test_comparison_run_flow_returns_rows_and_records_run(self):
        self.login()
        system_id, _ = self.create_local_system("השוואה מבוססת ריצה")
        self.client.post("/api/checks", json={"system_ids": [system_id]})
        today = date.today().isoformat()

        started_response = self.client.post(
            "/api/version-comparison/runs",
            json={
                "mode": "systems",
                "selectedDate": today,
                "system_ids": [system_id],
            },
        )
        self.assertEqual(started_response.status_code, 201)
        started = started_response.get_json()
        run_id = started["run_id"]
        self.assertEqual(started["total"], 1)
        self.assertEqual(started["systems"][0]["id"], system_id)

        status = self.client.get(f"/api/checks/runs/{run_id}").get_json()
        self.assertEqual(status["kind"], "comparison")

        # A comparison run must be finalized by its own endpoint, which also
        # computes the comparison rows.
        self.assertEqual(
            self.client.post(f"/api/checks/runs/{run_id}/finish").status_code,
            400,
        )

        check = self.client.post(
            f"/api/checks/runs/{run_id}/systems/{system_id}", json={}
        ).get_json()
        self.assertEqual(check["progress"], {"completed": 1, "total": 1})

        finished = self.client.post(
            f"/api/version-comparison/runs/{run_id}/finish"
        ).get_json()
        self.assertEqual(finished["run"]["status"], "success")
        self.assertEqual(finished["run"]["notes"], "Version comparison")
        self.assertEqual(finished["completed"], 1)
        row = finished["rows"][0]
        self.assertEqual(row["system_id"], system_id)
        self.assertEqual(row["current_version"], "1.10.0")
        # The run's own fresh check is excluded from the historical lookup,
        # so the earlier check of the same day is the historical match.
        self.assertEqual(row["historical_version"], "1.10.0")
        self.assertEqual(row["change"], "no_change")

        # Once finalized, the run is no longer active.
        self.assertEqual(
            self.client.post(
                f"/api/version-comparison/runs/{run_id}/finish"
            ).status_code,
            404,
        )


    def test_version_comparison_regular_system_and_missing_date(self):
        self.login()
        system_id, version_root = self.create_local_system("comparison regular")
        self.client.post("/api/checks", json={"system_ids": [system_id]})
        today = date.today().isoformat()

        response = self.client.post(
            "/api/version-comparison",
            json={
                "mode": "systems",
                "selectedDate": today,
                "system_ids": [system_id],
            },
        )
        self.assertEqual(response.status_code, 200)
        rows = response.get_json()
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["system_name"], "comparison regular")
        self.assertEqual(rows[0]["pod_name"], "")
        self.assertEqual(rows[0]["current_version"], "1.10.0")
        self.assertEqual(rows[0]["historical_version"], "1.10.0")
        self.assertEqual(rows[0]["change"], "no_change")

        with self.app.app_context():
            db = get_session()
            history_row = db.scalar(
                select(VersionHistory)
                .where(VersionHistory.system_id == system_id)
                .order_by(VersionHistory.checked_at.desc())
            )
            history_row.new_version = ""
            history_row.previous_version = "1.1.3"
            db.commit()
        fallback = self.client.post(
            "/api/version-comparison",
            json={
                "mode": "systems",
                "selectedDate": today,
                "system_ids": [system_id],
            },
        )
        self.assertEqual(fallback.status_code, 200)
        self.assertEqual(fallback.get_json()[0]["historical_version"], "1.1.3")

        with self.app.app_context():
            db = get_session()
            history_row = db.scalar(
                select(VersionHistory)
                .where(VersionHistory.system_id == system_id)
                .order_by(VersionHistory.checked_at.desc())
            )
            history_row.new_version = "-"
            history_row.previous_version = "null"
            db.commit()
        empty_versions = self.client.post(
            "/api/version-comparison",
            json={
                "mode": "systems",
                "selectedDate": today,
                "system_ids": [system_id],
            },
        )
        self.assertEqual(empty_versions.status_code, 200)
        self.assertEqual(empty_versions.get_json()[0]["historical_version"], "-")
        self.assertEqual(empty_versions.get_json()[0]["change"], "missing_historical")

        missing = self.client.post(
            "/api/version-comparison",
            json={
                "mode": "systems",
                "selectedDate": (date.today() - timedelta(days=10)).isoformat(),
                "system_ids": [system_id],
            },
        )
        self.assertEqual(missing.status_code, 200)
        self.assertEqual(missing.get_json()[0]["change"], "missing_historical")

        future = self.client.post(
            "/api/version-comparison",
            json={
                "mode": "systems",
                "selectedDate": (date.today() + timedelta(days=1)).isoformat(),
                "system_ids": [system_id],
            },
        )
        self.assertEqual(future.status_code, 400)


    def test_version_comparison_uses_nearest_previous_check_when_exact_date_missing(self):
        self.login()
        system_id, _version_root = self.create_local_system("comparison previous")
        self.client.post("/api/checks", json={"system_ids": [system_id]})
        selected_date = date.today().isoformat()
        with self.app.app_context():
            db = get_session()
            history_row = db.scalar(
                select(VersionHistory)
                .where(VersionHistory.system_id == system_id)
                .order_by(VersionHistory.checked_at.desc())
            )
            history_row.checked_at = datetime.now(timezone.utc) - timedelta(days=1)
            db.commit()

        response = self.client.post(
            "/api/version-comparison",
            json={
                "mode": "systems",
                "selectedDate": selected_date,
                "system_ids": [system_id],
            },
        )
        self.assertEqual(response.status_code, 200)
        row = response.get_json()[0]
        self.assertEqual(row["historical_match"], "previous")
        self.assertEqual(row["historical_version"], "1.10.0")
        self.assertIn("לפני תאריך זה", row["details"])

        excel = self.client.post(
            "/api/export/comparison/excel",
            json={"rows": [row]},
        )
        workbook = load_workbook(BytesIO(excel.data), read_only=True)
        exported_rows = list(workbook.active.iter_rows(values_only=True))
        self.assertIn("לפני תאריך זה", exported_rows[1][9])
        workbook.close()


    def test_version_comparison_no_previous_check_explains_missing_history(self):
        self.login()
        system_id, _version_root = self.create_local_system("comparison no previous")
        self.client.post("/api/checks", json={"system_ids": [system_id]})
        response = self.client.post(
            "/api/version-comparison",
            json={
                "mode": "systems",
                "selectedDate": (date.today() - timedelta(days=10)).isoformat(),
                "system_ids": [system_id],
            },
        )
        self.assertEqual(response.status_code, 200)
        row = response.get_json()[0]
        self.assertEqual(row["historical_match"], "none")
        self.assertEqual(row["historical_version"], "-")
        self.assertIn("לא קיימת בדיקה קודמת", row["details"])


    def test_version_comparison_runs_fresh_check_and_updates_versions_state(self):
        self.login()
        system_id, version_root = self.create_local_system(
            "comparison fresh single"
        )
        self.client.post("/api/checks", json={"system_ids": [system_id]})
        historical_date = date.today() - timedelta(days=1)
        old_timestamp = datetime(2020, 1, 1, tzinfo=timezone.utc)
        with self.app.app_context():
            db = get_session()
            system = db.get(System, system_id)
            system.last_checked_at = old_timestamp
            history = db.scalar(
                select(VersionHistory)
                .where(VersionHistory.system_id == system_id)
                .order_by(VersionHistory.id.desc())
            )
            history.checked_at = datetime.combine(
                historical_date,
                datetime.min.time(),
                tzinfo=timezone.utc,
            )
            run_count_before = len(list(db.scalars(select(VersionCheckRun))))
            db.commit()

        (version_root / "2.0.0").mkdir()
        response = self.client.post(
            "/api/version-comparison",
            json={
                "mode": "systems",
                "selectedDate": historical_date.isoformat(),
                "system_ids": [system_id],
            },
        )
        self.assertEqual(response.status_code, 200)
        row = response.get_json()[0]
        self.assertEqual(row["current_version"], "2.0.0")
        self.assertEqual(row["historical_version"], "1.10.0")
        self.assertNotEqual(
            row["current_checked_at"],
            old_timestamp.isoformat().replace("+00:00", "Z"),
        )

        versions_row = next(
            item for item in self.client.get("/api/systems").get_json()
            if item["id"] == system_id
        )
        self.assertEqual(versions_row["latest_version"], "2.0.0")
        self.assertEqual(
            versions_row["last_checked_at"],
            row["current_checked_at"],
        )
        with self.app.app_context():
            db = get_session()
            self.assertEqual(
                len(list(db.scalars(select(VersionCheckRun)))),
                run_count_before + 1,
            )
            latest_history = db.scalar(
                select(VersionHistory)
                .where(VersionHistory.system_id == system_id)
                .order_by(VersionHistory.id.desc())
            )
            self.assertEqual(latest_history.new_version, "2.0.0")


    def test_version_comparison_checks_all_selected_systems_before_results(self):
        self.login()
        first_id, first_root = self.create_local_system(
            "comparison fresh multiple one"
        )
        second_id, second_root = self.create_local_system(
            "comparison fresh multiple two"
        )
        self.client.post(
            "/api/checks",
            json={"system_ids": [first_id, second_id]},
        )
        historical_date = date.today() - timedelta(days=1)
        with self.app.app_context():
            db = get_session()
            for history in db.scalars(
                select(VersionHistory).where(
                    VersionHistory.system_id.in_([first_id, second_id])
                )
            ):
                history.checked_at = datetime.combine(
                    historical_date,
                    datetime.min.time(),
                    tzinfo=timezone.utc,
                )
            db.commit()

        (first_root / "2.1.0").mkdir()
        (second_root / "3.2.0").mkdir()
        response = self.client.post(
            "/api/version-comparison",
            json={
                "mode": "systems",
                "selectedDate": historical_date.isoformat(),
                "system_ids": [first_id, second_id],
            },
        )
        self.assertEqual(response.status_code, 200)
        rows = {
            row["system_id"]: row
            for row in response.get_json()
        }
        self.assertEqual(rows[first_id]["current_version"], "2.1.0")
        self.assertEqual(rows[second_id]["current_version"], "3.2.0")
        self.assertTrue(rows[first_id]["current_checked_at"])
        self.assertTrue(rows[second_id]["current_checked_at"])

        current_systems = {
            row["id"]: row
            for row in self.client.get("/api/systems").get_json()
        }
        self.assertEqual(current_systems[first_id]["latest_version"], "2.1.0")
        self.assertEqual(current_systems[second_id]["latest_version"], "3.2.0")
        self.assertEqual(
            current_systems[first_id]["last_checked_at"],
            rows[first_id]["current_checked_at"],
        )
        self.assertEqual(
            current_systems[second_id]["last_checked_at"],
            rows[second_id]["current_checked_at"],
        )


    def test_version_comparison_current_version_uses_non_empty_fallback(self):
        self.login()
        system_id, _version_root = self.create_local_system(
            "comparison version fallback"
        )
        self.client.post("/api/checks", json={"system_ids": [system_id]})
        current = next(
            row for row in self.client.get("/api/systems").get_json()
            if row["id"] == system_id
        )
        fresh_timestamp = datetime.now(timezone.utc).isoformat().replace(
            "+00:00",
            "Z",
        )
        check_result = {
            **current,
            "status": "success",
            "current_version": "-",
            "new_version": "",
            "version": "null",
            "latest_version": "1.10.0",
            "last_checked_at": fresh_timestamp,
            "execution_id": 999_999,
            "pod_results": [],
            "message": "fresh result",
        }
        with patch(
            "Backend.routes.comparisons.VersionService.check_systems",
            return_value=[check_result],
        ):
            response = self.client.post(
                "/api/version-comparison",
                json={
                    "mode": "systems",
                    "selectedDate": date.today().isoformat(),
                    "system_ids": [system_id],
                },
            )

        self.assertEqual(response.status_code, 200)
        row = response.get_json()[0]
        self.assertEqual(row["current_version"], "1.10.0")
        self.assertEqual(row["current_checked_at"], fresh_timestamp)
        self.assertEqual(row["historical_version"], "1.10.0")


    @patch.object(OpenShiftService, "check")
    def test_version_comparison_pod_and_process_modes_and_exports(
        self,
        openshift_check,
    ):
        demo_pods = load_demo_pod_results()

        def fresh_pod_result(system):
            pods = demo_pods[system.system_name]
            selected = set(system.selected_pods or [])
            if selected:
                pods = [pod for pod in pods if pod["name"] in selected]
            return CheckResult(
                "success",
                pod_results=[dict(pod) for pod in pods],
                message="Fresh OpenShift comparison check",
            )

        openshift_check.side_effect = fresh_pod_result
        seed_demo_data(self.app)
        systems = self.client.get("/api/systems").get_json()
        system_b1 = next(
            system for system in systems
            if system["system_name"] == "SystemB_1"
        )
        history = self.client.get("/api/history").get_json()
        pod_history = next(
            item for item in history
            if item["system_name"] == "SystemB_1"
            and item["pod_name"] == "orders-api-7f4c"
        )
        selected_date = pod_history["checked_at"][:10]

        pod_response = self.client.post(
            "/api/version-comparison",
            json={
                "mode": "systems",
                "selectedDate": selected_date,
                "system_ids": [system_b1["id"]],
                "pod_selections": {str(system_b1["id"]): ["orders-api-7f4c"]},
            },
        )
        self.assertEqual(pod_response.status_code, 200)
        self.assertTrue(openshift_check.called)
        self.assertEqual(
            openshift_check.call_args.args[0].selected_pods,
            ("orders-api-7f4c",),
        )
        pod_rows = pod_response.get_json()
        self.assertEqual(len(pod_rows), 1)
        self.assertEqual(pod_rows[0]["pod_name"], "orders-api-7f4c")
        self.assertEqual(pod_rows[0]["current_version"], "2.4.1")

        with self.app.app_context():
            db = get_session()
            pod_history_row = db.scalar(
                select(VersionHistory)
                .where(
                    VersionHistory.system_id == system_b1["id"],
                    VersionHistory.pod_name == "orders-api-7f4c",
                    ~VersionHistory.execution.has(
                        VersionCheckRun.notes == "Version comparison"
                    ),
                )
                .order_by(VersionHistory.checked_at.desc())
            )
            pod_history_row.new_version = None
            pod_history_row.previous_version = "2.4.0"
            db.commit()
        pod_fallback = self.client.post(
            "/api/version-comparison",
            json={
                "mode": "systems",
                "selectedDate": selected_date,
                "system_ids": [system_b1["id"]],
                "pod_selections": {str(system_b1["id"]): ["orders-api-7f4c"]},
            },
        )
        self.assertEqual(pod_fallback.status_code, 200)
        pod_rows = pod_fallback.get_json()
        self.assertEqual(pod_rows[0]["historical_version"], "2.4.0")

        with self.app.app_context():
            db = get_session()
            pod_history_rows = list(db.scalars(
                select(VersionHistory)
                .where(
                    VersionHistory.system_id == system_b1["id"],
                    VersionHistory.pod_name == "orders-api-7f4c",
                )
            ))
            for pod_history_row in pod_history_rows:
                pod_history_row.checked_at = (
                    datetime.now(timezone.utc) - timedelta(days=1)
                )
            db.commit()
        pod_previous = self.client.post(
            "/api/version-comparison",
            json={
                "mode": "systems",
                "selectedDate": date.today().isoformat(),
                "system_ids": [system_b1["id"]],
                "pod_selections": {str(system_b1["id"]): ["orders-api-7f4c"]},
            },
        )
        self.assertEqual(pod_previous.status_code, 200)
        pod_previous_row = pod_previous.get_json()[0]
        self.assertEqual(pod_previous_row["pod_name"], "orders-api-7f4c")
        self.assertEqual(pod_previous_row["historical_match"], "previous")

        self.login()
        process = self.client.post(
            "/api/processes",
            json={
                "process_name": "comparison pod process",
                "system_ids": [system_b1["id"]],
                "pod_selections": {str(system_b1["id"]): ["orders-api-7f4c"]},
            },
        ).get_json()
        process_response = self.client.post(
            "/api/version-comparison",
            json={
                "mode": "processes",
                "selectedDate": selected_date,
                "processIds": [process["id"]],
            },
        )
        self.assertEqual(process_response.status_code, 200)
        self.assertEqual(
            [row["pod_name"] for row in process_response.get_json()],
            ["orders-api-7f4c"],
        )

        excel = self.client.post(
            "/api/export/comparison/excel",
            json={"rows": pod_rows},
        )
        self.assertEqual(excel.status_code, 200)
        workbook = load_workbook(BytesIO(excel.data), read_only=True)
        rows = list(workbook.active.iter_rows(values_only=True))
        self.assertIn("Pod Name", rows[0])
        self.assertEqual(rows[1][2], "orders-api-7f4c")
        self.assertEqual(rows[1][5], "2.4.0")
        workbook.close()

        csv_response = self.client.post(
            "/api/export/comparison/csv",
            json={"rows": pod_rows},
        )
        self.assertEqual(csv_response.status_code, 200)
        self.assertIn("orders-api-7f4c", csv_response.data.decode("utf-8-sig"))


    @patch.object(OpenShiftService, "check")
    def test_version_comparison_maps_fresh_versions_for_both_pod_systems(
        self,
        openshift_check,
    ):
        demo_pods = load_demo_pod_results()

        def fresh_pod_result(system):
            selected = set(system.selected_pods or [])
            pods = [
                dict(pod)
                for pod in demo_pods[system.system_name]
                if not selected or pod["name"] in selected
            ]
            return CheckResult("success", pod_results=pods)

        openshift_check.side_effect = fresh_pod_result
        seed_demo_data(self.app)
        systems = {
            system["system_name"]: system
            for system in self.client.get("/api/systems").get_json()
            if system["system_name"] in {"SystemB_1", "SystemB_2"}
        }
        selections = {
            str(system["id"]): [system["pod_results"][0]["name"]]
            for system in systems.values()
        }
        expected = {
            system["pod_results"][0]["name"]: system["pod_results"][0]["version"]
            for system in systems.values()
        }
        response = self.client.post(
            "/api/version-comparison",
            json={
                "mode": "systems",
                "selectedDate": date.today().isoformat(),
                "system_ids": [system["id"] for system in systems.values()],
                "pod_selections": selections,
            },
        )
        self.assertEqual(response.status_code, 200)
        rows = response.get_json()
        self.assertEqual(len(rows), 2)
        self.assertEqual(
            {row["pod_name"]: row["current_version"] for row in rows},
            expected,
        )
        self.assertTrue(all(row["current_checked_at"] for row in rows))


if __name__ == "__main__":
    unittest.main()
