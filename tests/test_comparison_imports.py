import shutil
import unittest
from io import BytesIO
from unittest.mock import patch

from openpyxl import load_workbook
from sqlalchemy import select

from Backend.database import get_session
from Backend.models import VersionCheckRun, VersionHistory
from Backend.services.export_service import ExportService
from Backend.services.openshift_service import OpenShiftService
from Backend.services.result import CheckResult
from tools.seed_demo_data import load_demo_pod_results, seed_demo_data

from tests.base import AtlasTestCase


class ComparisonImportsTestCase(AtlasTestCase):
    def test_import_comparison_run_flow(self):
        self.login()
        current = self.create_manual_system("ייבוא מבוסס ריצה", version="2.0.0")
        imported = ExportService.excel([{
            "system_name": "ייבוא מבוסס ריצה",
            "subsystem_name": "שרת 01",
            "version": "1.0.0",
            "last_checked_at": "2026-06-28T09:30:00Z",
            "last_status": "success",
        }])

        started_response = self.client.post(
            "/api/version-comparison/import/runs",
            data={
                "file": (BytesIO(imported.getvalue()), "atlas_versions.xlsx")
            },
            content_type="multipart/form-data",
        )
        self.assertEqual(started_response.status_code, 201)
        started = started_response.get_json()
        run_id = started["run_id"]
        self.assertEqual(started["total"], 1)
        self.assertEqual(started["systems"][0]["id"], current["id"])

        status = self.client.get(f"/api/checks/runs/{run_id}").get_json()
        self.assertEqual(status["kind"], "comparison_import")

        self.client.post(
            f"/api/checks/runs/{run_id}/systems/{current['id']}", json={}
        )
        finished = self.client.post(
            f"/api/version-comparison/import/runs/{run_id}/finish"
        ).get_json()
        self.assertEqual(finished["run"]["notes"], "Version comparison import")
        self.assertEqual(finished["run"]["status"], "success")
        row = finished["rows"][0]
        self.assertEqual(row["current_version"], "2.0.0")
        self.assertEqual(row["historical_version"], "1.0.0")
        self.assertEqual(row["change"], "changed")
        self.assertEqual(row["historical_match"], "imported")

        self.assertEqual(
            self.client.post(
                f"/api/version-comparison/import/runs/{run_id}/finish"
            ).status_code,
            404,
        )


    def test_import_comparison_run_without_checkable_systems_is_immediate(self):
        self.login()
        imported = ExportService.excel([{
            "system_name": "מערכת שאינה קיימת",
            "subsystem_name": "שרת 09",
            "version": "1.0.0",
            "last_checked_at": "2026-06-28T09:30:00Z",
            "last_status": "success",
        }])
        with self.app.app_context():
            runs_before = len(list(
                get_session().scalars(select(VersionCheckRun))
            ))
        response = self.client.post(
            "/api/version-comparison/import/runs",
            data={
                "file": (BytesIO(imported.getvalue()), "atlas_versions.xlsx")
            },
            content_type="multipart/form-data",
        )
        self.assertEqual(response.status_code, 200)
        data = response.get_json()
        self.assertIsNone(data["run_id"])
        self.assertEqual(data["rows"][0]["change"], "missing_current")
        with self.app.app_context():
            self.assertEqual(
                len(list(get_session().scalars(select(VersionCheckRun)))),
                runs_before,
            )


    def test_imported_versions_excel_comparison_records_a_check_run(self):
        self.login()
        current = self.create_manual_system(
            "import comparison",
            version="2.0.0",
        )
        imported = ExportService.excel([{
            "system_name": "import comparison",
            "subsystem_name": "שרת 01",
            "version": "1.0.0",
            "last_checked_at": "2026-06-28T09:30:00Z",
            "last_status": "success",
        }])

        with self.app.app_context():
            runs_before = len(list(
                get_session().scalars(select(VersionCheckRun))
            ))

        response = self.client.post(
            "/api/version-comparison/import",
            data={
                "file": (
                    BytesIO(imported.getvalue()),
                    "atlas_versions_20260628.xlsx",
                )
            },
            content_type="multipart/form-data",
        )
        self.assertEqual(response.status_code, 200)
        row = response.get_json()[0]
        self.assertEqual(row["system_id"], current["id"])
        self.assertEqual(row["historical_version"], "1.0.0")
        self.assertEqual(row["current_version"], "2.0.0")
        self.assertEqual(row["change"], "changed")
        self.assertEqual(row["historical_match"], "imported")
        self.assertTrue(row["historical_checked_at"].endswith("Z"))

        with self.app.app_context():
            db = get_session()
            runs = list(db.scalars(
                select(VersionCheckRun).order_by(VersionCheckRun.id)
            ))
            self.assertEqual(len(runs), runs_before + 1)
            run = runs[-1]
            self.assertEqual(run.notes, "Version comparison import")
            self.assertEqual(run.initiated_by, "admin")
            self.assertEqual(run.status, "success")
            self.assertIsNotNone(run.finished_at)
            history = list(db.scalars(
                select(VersionHistory).where(
                    VersionHistory.execution_id == run.id
                )
            ))
            self.assertEqual(len(history), 1)
            self.assertEqual(history[0].system_id, current["id"])
            self.assertEqual(history[0].new_version, "2.0.0")
            # Manual systems are recorded with the "sa" (stand-alone) status.
            self.assertEqual(history[0].status, "sa")

        listed = self.client.get("/api/history").get_json()
        self.assertTrue(any(
            item["system_name"] == "import comparison"
            and item["new_version"] == "2.0.0"
            for item in listed
        ))

        exported = self.client.post(
            "/api/export/comparison/excel",
            json={"rows": [row]},
        )
        self.assertEqual(exported.status_code, 200)
        workbook = load_workbook(BytesIO(exported.data), read_only=True)
        export_rows = list(workbook.active.iter_rows(values_only=True))
        workbook.close()
        self.assertEqual(export_rows[1][3], "2.0.0")
        self.assertEqual(export_rows[1][5], "1.0.0")


    @patch.object(OpenShiftService, "check")
    def test_imported_versions_excel_matches_pods_and_reports_removed_items(
        self,
        openshift_check,
    ):
        demo_pods = load_demo_pod_results()

        def fresh_pod_result(config):
            pods = demo_pods[config.system_name]
            selected = set(config.selected_pods or [])
            if selected:
                pods = [pod for pod in pods if pod["name"] in selected]
            return CheckResult(
                "success",
                pod_results=[dict(pod) for pod in pods],
                message="Fresh import check",
            )

        openshift_check.side_effect = fresh_pod_result
        seed_demo_data(self.app)
        with self.app.app_context():
            runs_before = len(list(
                get_session().scalars(select(VersionCheckRun))
            ))
        imported = ExportService.excel([
            {
                "system_name": "SystemB_1",
                "subsystem_name": "namespace_B_1",
                "connection_type": "OPENSHIFT_PODS",
                "pod_name": "orders-api-7f4c",
                "version": "2.4.0",
                "last_checked_at": "2026-06-28T09:30:00Z",
            },
            {
                "system_name": "SystemB_1",
                "subsystem_name": "namespace_B_1",
                "connection_type": "OPENSHIFT_PODS",
                "pod_name": "removed-pod",
                "version": "9.9.9",
            },
            {
                "system_name": "removed-system",
                "subsystem_name": "removed-namespace",
                "version": "3.0.0",
            },
        ])
        response = self.client.post(
            "/api/version-comparison/import",
            data={"file": (BytesIO(imported.getvalue()), "atlas_versions.xlsx")},
            content_type="multipart/form-data",
        )
        self.assertEqual(response.status_code, 200)
        rows = response.get_json()
        pod = next(row for row in rows if row["pod_name"] == "orders-api-7f4c")
        removed_pod = next(row for row in rows if row["pod_name"] == "removed-pod")
        removed_system = next(
            row for row in rows if row["system_name"] == "removed-system"
        )
        self.assertEqual(pod["current_version"], "2.4.1")
        self.assertEqual(pod["historical_version"], "2.4.0")
        self.assertEqual(removed_pod["current_version"], "-")
        self.assertIn("אינם קיימים עוד", removed_pod["details"])
        self.assertEqual(removed_system["current_version"], "-")
        self.assertIn("אינה קיימת עוד", removed_system["details"])

        # Only the pod that still exists is checked; removed rows never are.
        self.assertTrue(openshift_check.called)
        self.assertEqual(
            openshift_check.call_args.args[0].selected_pods,
            ("orders-api-7f4c",),
        )
        with self.app.app_context():
            db = get_session()
            runs = list(db.scalars(
                select(VersionCheckRun).order_by(VersionCheckRun.id)
            ))
            self.assertEqual(len(runs), runs_before + 1)
            run = runs[-1]
            self.assertEqual(run.notes, "Version comparison import")
            # SystemB_1 still has a previously-failed pod (orders-scheduler-91ab)
            # that this scoped import did not re-check, so the overall status
            # must stay "partial" rather than flipping to "success" just because
            # the one re-checked pod passed.
            self.assertEqual(run.status, "partial")
            history = list(db.scalars(
                select(VersionHistory).where(
                    VersionHistory.execution_id == run.id
                )
            ))
            self.assertEqual(len(history), 1)
            self.assertEqual(history[0].pod_name, "orders-api-7f4c")
            self.assertEqual(history[0].new_version, "2.4.1")


    def test_imported_versions_excel_rejects_non_atlas_workbooks(self):
        from openpyxl import Workbook

        workbook = Workbook()
        workbook.active.append(["System", "Version"])
        stream = BytesIO()
        workbook.save(stream)
        workbook.close()

        invalid_workbook = self.client.post(
            "/api/version-comparison/import",
            data={"file": (BytesIO(stream.getvalue()), "versions.xlsx")},
            content_type="multipart/form-data",
        )
        self.assertEqual(invalid_workbook.status_code, 400)
        self.assertIn("אינו ייצוא גרסאות תקין", invalid_workbook.get_json()["error"])

        wrong_extension = self.client.post(
            "/api/version-comparison/import",
            data={"file": (BytesIO(b"not excel"), "versions.xls")},
            content_type="multipart/form-data",
        )
        self.assertEqual(wrong_extension.status_code, 400)
        self.assertIn(".xlsx", wrong_extension.get_json()["error"])

        # A rejected file never starts a check, so no run is recorded.
        with self.app.app_context():
            self.assertEqual(
                list(get_session().scalars(select(VersionCheckRun))),
                [],
            )


    def test_imported_versions_excel_without_matching_systems_creates_no_run(self):
        imported = ExportService.excel([{
            "system_name": "ghost-system",
            "subsystem_name": "ghost-namespace",
            "version": "1.0.0",
        }])
        response = self.client.post(
            "/api/version-comparison/import",
            data={"file": (BytesIO(imported.getvalue()), "atlas_versions.xlsx")},
            content_type="multipart/form-data",
        )
        self.assertEqual(response.status_code, 200)
        rows = response.get_json()
        self.assertEqual(rows[0]["current_version"], "-")
        self.assertIn("אינה קיימת עוד", rows[0]["details"])
        with self.app.app_context():
            self.assertEqual(
                list(get_session().scalars(select(VersionCheckRun))),
                [],
            )


    def test_imported_versions_excel_records_failed_checks_in_history(self):
        self.login()
        system_id, version_root = self.create_local_system("import failure")
        self.client.post("/api/checks", json={"system_ids": [system_id]})
        imported = ExportService.excel([{
            "system_name": "import failure",
            "subsystem_name": "שרת 01",
            "version": "1.2.0",
        }])
        shutil.rmtree(version_root)

        response = self.client.post(
            "/api/version-comparison/import",
            data={"file": (BytesIO(imported.getvalue()), "atlas_versions.xlsx")},
            content_type="multipart/form-data",
        )
        self.assertEqual(response.status_code, 200)
        with self.app.app_context():
            db = get_session()
            run = db.scalars(
                select(VersionCheckRun).order_by(VersionCheckRun.id.desc())
            ).first()
            self.assertIsNotNone(run)
            self.assertEqual(run.notes, "Version comparison import")
            self.assertEqual(run.status, "failed")
            self.assertIsNotNone(run.finished_at)
            history = list(db.scalars(
                select(VersionHistory).where(
                    VersionHistory.execution_id == run.id
                )
            ))
            self.assertEqual(len(history), 1)
            self.assertEqual(history[0].status, "failed")
            self.assertTrue(history[0].message)


if __name__ == "__main__":
    unittest.main()
