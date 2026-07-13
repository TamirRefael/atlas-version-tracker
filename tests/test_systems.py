import unittest
from datetime import date, datetime, timedelta, timezone
from io import BytesIO
from unittest.mock import patch

from openpyxl import load_workbook
from sqlalchemy import select

from Backend import database
from Backend.database import get_session
from Backend.models import System, VersionHistory

from tests.base import AtlasTestCase


class SystemsTestCase(AtlasTestCase):
    def test_connection_type_validation_messages(self):
        self.login()
        invalid_cases = (
            (
                self.base_payload("SSH", "SSH_COMMAND"),
                "עבור חיבור SSH חובה",
            ),
            (
                self.base_payload("URL", "URL_VERSION"),
                "עבור חיבור URL חובה",
            ),
            (
                self.base_payload("LOCAL", "LOCAL_FOLDER_VERSION"),
                "עבור בדיקת תיקייה מקומית חובה",
            ),
            (
                self.base_payload("OPENSHIFT", "OPENSHIFT_PODS"),
                "עבור OpenShift חובה",
            ),
            (
                # The EXTERNAL_SCRIPT connection type was retired and must
                # be rejected as an unknown type.
                self.base_payload("SCRIPT", "EXTERNAL_SCRIPT"),
                "סוג ההתחברות אינו חוקי",
            ),
            (
                self.base_payload("MANUAL", "MANUAL_VERSION"),
                "עבור חיבור ידני חובה",
            ),
        )
        for payload, expected_message in invalid_cases:
            with self.subTest(connection_type=payload["connection_type"]):
                response = self.client.post("/api/systems", json=payload)
                self.assertEqual(response.status_code, 400)
                self.assertIn(expected_message, response.get_json()["error"])

        valid_cases = (
            {
                **self.base_payload("SSH תקין", "SSH_COMMAND"),
                "host": "10.0.0.1",
                "username": "demo",
                "password": "secret",
                "command": "version",
            },
            {
                **self.base_payload("URL תקין", "URL_VERSION"),
                "url": "https://example.local/version",
            },
            {
                **self.base_payload("תיקייה תקינה", "LOCAL_FOLDER_VERSION"),
                "local_path": r"C:\Versions",
            },
            {
                **self.base_payload("OpenShift תקין", "OPENSHIFT_PODS"),
                "host": "https://openshift.local",
                "namespace": "demo",
                "token": "secret-token",
            },
            {
                **self.base_payload("ידני תקין", "MANUAL_VERSION"),
                "manual_version": "4.2.0",
            },
        )
        for payload in valid_cases:
            with self.subTest(connection_type=payload["connection_type"]):
                self.assertEqual(
                    self.client.post("/api/systems", json=payload).status_code,
                    201,
                )


    def test_optional_system_columns_are_nullable(self):
        optional_columns = {
            "host", "url", "local_path", "namespace", "username", "password",
            "token", "command", "parser_type", "latest_version",
            "last_checked_at", "description",
            "manual_version",
        }
        with database.engine.connect() as connection:
            table_info = connection.exec_driver_sql(
                "PRAGMA table_info(systems)"
            ).fetchall()
        nullability = {row[1]: row[3] == 0 for row in table_info}
        self.assertTrue(all(nullability[name] for name in optional_columns))


    def test_password_and_token_are_never_returned(self):
        self.login()
        sensitive_fields = {
            "password",
            "token",
            "secret",
            "credentials",
            "api_key",
            "private_key",
            "access_token",
            "refresh_token",
        }
        secret_values = {"secret-password", "secret-token"}

        def assert_safe(payload):
            if isinstance(payload, dict):
                self.assertTrue(
                    sensitive_fields.isdisjoint(
                        {str(key).lower() for key in payload}
                    )
                )
                for value in payload.values():
                    assert_safe(value)
            elif isinstance(payload, list):
                for value in payload:
                    assert_safe(value)
            elif isinstance(payload, str):
                self.assertNotIn(payload, secret_values)

        ssh_payload = {
            **self.base_payload("SSH סודי", "SSH_COMMAND"),
            "host": "10.0.0.2",
            "username": "demo",
            "password": "secret-password",
            "command": "version",
        }
        url_payload = {
            **self.base_payload("URL סודי", "URL_VERSION"),
            "url": "https://example.local/version",
            "token": "secret-token",
        }
        ssh_response = self.client.post("/api/systems", json=ssh_payload)
        url_response = self.client.post("/api/systems", json=url_payload)
        self.assertEqual(ssh_response.status_code, 201)
        self.assertEqual(url_response.status_code, 201)

        ssh_payload["description"] = "updated"
        update_response = self.client.put(
            f"/api/systems/{ssh_response.get_json()['id']}",
            json=ssh_payload,
        )
        process_response = self.client.post(
            "/api/processes",
            json={
                "process_name": "תהליך סודי",
                "system_ids": [
                    ssh_response.get_json()["id"],
                    url_response.get_json()["id"],
                ],
            },
        )
        self.assertEqual(update_response.status_code, 200)
        self.assertEqual(process_response.status_code, 201)

        for response in (
            ssh_response,
            url_response,
            update_response,
            process_response,
            self.client.get("/api/systems"),
            self.client.get("/api/processes"),
        ):
            assert_safe(response.get_json())


    def test_empty_secret_update_keeps_existing_values(self):
        self.login()
        ssh_payload = {
            **self.base_payload("SSH סודי", "SSH_COMMAND"),
            "host": "10.0.0.2",
            "username": "demo",
            "password": "secret-password",
            "command": "version",
        }
        ssh_id = self.client.post("/api/systems", json=ssh_payload).get_json()["id"]
        url_payload = {
            **self.base_payload("URL סודי", "URL_VERSION"),
            "url": "https://example.local/version",
            "token": "secret-token",
        }
        url_id = self.client.post("/api/systems", json=url_payload).get_json()["id"]

        with self.app.app_context():
            db = get_session()
            stored_password = db.get(System, ssh_id).password
            stored_token = db.get(System, url_id).token
            self.assertTrue(stored_password.startswith("enc:v1:"))
            self.assertTrue(stored_token.startswith("enc:v1:"))

        ssh_payload["password"] = ""
        url_payload["token"] = ""
        self.assertEqual(
            self.client.put(f"/api/systems/{ssh_id}", json=ssh_payload).status_code,
            200,
        )
        self.assertEqual(
            self.client.put(f"/api/systems/{url_id}", json=url_payload).status_code,
            200,
        )
        with self.app.app_context():
            db = get_session()
            self.assertEqual(db.get(System, ssh_id).password, stored_password)
            self.assertEqual(db.get(System, url_id).token, stored_token)


    def test_local_folder_version_check_still_works(self):
        self.login()
        system_id, _ = self.create_local_system()
        response = self.client.post("/api/checks", json={"system_ids": [system_id]})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json()[0]["version"], "1.10.0")


    def test_manual_system_check_edit_history_comparison_process_and_exports(self):
        self.login()
        manual = self.create_manual_system(version="1.0.0")
        system_id = manual["id"]
        self.assertEqual(manual["manual_version"], "1.0.0")
        self.assertEqual(manual["latest_version"], "1.0.0")
        self.assertEqual(manual["last_status"], "sa")

        with (
            patch(
                "Backend.services.ssh_service.SSHService.check"
            ) as ssh_check,
            patch(
                "Backend.services.url_service.URLService.check"
            ) as url_check,
            patch(
                "Backend.services.openshift_service.OpenShiftService.check"
            ) as openshift_check,
        ):
            checked = self.client.post(
                "/api/checks",
                json={"system_ids": [system_id], "use_cache": False},
            )
            ssh_check.assert_not_called()
            url_check.assert_not_called()
            openshift_check.assert_not_called()
        self.assertEqual(checked.status_code, 200)
        checked_row = checked.get_json()[0]
        self.assertEqual(checked_row["status"], "sa")
        self.assertEqual(checked_row["version"], "1.0.0")
        self.assertEqual(
            checked_row["raw_output"],
            "Manual version: 1.0.0",
        )
        self.assertEqual(
            checked_row["message"],
            "Manual version loaded from Atlas database",
        )

        updated = self.client.put(
            f"/api/systems/{system_id}/manual-version",
            json={
                "new_version": "2.0.0",
                "note": "Deployment approved",
                "system_name": "must not change",
                "subsystem_name": "must not change",
                "is_active": False,
            },
        )
        self.assertEqual(updated.status_code, 200)
        self.assertEqual(updated.get_json()["latest_version"], "2.0.0")
        self.assertEqual(updated.get_json()["last_status"], "sa")
        self.assertEqual(updated.get_json()["system_name"], "מערכת ידנית")
        self.assertEqual(updated.get_json()["subsystem_name"], "שרת 01")
        self.assertEqual(updated.get_json()["description"], "מערכת מופרדת")
        self.assertTrue(updated.get_json()["is_active"])

        same = self.client.put(
            f"/api/systems/{system_id}/manual-version",
            json={"new_version": "2.0.0"},
        )
        self.assertEqual(same.status_code, 200)
        self.assertFalse(same.get_json()["is_changed"])

        empty_version = self.client.put(
            f"/api/systems/{system_id}/manual-version",
            json={"new_version": ""},
        )
        self.assertEqual(empty_version.status_code, 400)
        local_id, _ = self.create_local_system("not manual")
        wrong_type = self.client.put(
            f"/api/systems/{local_id}/manual-version",
            json={"new_version": "9.9.9"},
        )
        self.assertEqual(wrong_type.status_code, 400)

        history = [
            row for row in self.client.get("/api/history").get_json()
            if row["system_id"] == system_id
        ]
        # Creation, the note update, and the unchanged resubmit are all
        # recorded; the plain /api/checks run adds the fourth row.
        self.assertEqual(len(history), 4)
        creation_row = history[-1]
        self.assertEqual(creation_row["message"], "Manual version created")
        self.assertEqual(creation_row["new_version"], "1.0.0")
        self.assertIsNone(creation_row["previous_version"])
        self.assertFalse(creation_row["is_changed"])
        self.assertEqual(history[0]["previous_version"], "2.0.0")
        self.assertEqual(history[0]["new_version"], "2.0.0")
        self.assertFalse(history[0]["is_changed"])
        self.assertEqual(history[0]["status"], "sa")
        self.assertEqual(history[0]["pod_name"], "-")
        self.assertEqual(history[0]["message"], "Manual version updated")
        self.assertEqual(history[1]["previous_version"], "1.0.0")
        self.assertEqual(history[1]["new_version"], "2.0.0")
        self.assertTrue(history[1]["is_changed"])
        self.assertEqual(
            history[1]["message"],
            "Manual version updated: Deployment approved",
        )

        with self.app.app_context():
            db = get_session()
            first_history = db.scalar(
                select(VersionHistory)
                .where(VersionHistory.system_id == system_id)
                .order_by(VersionHistory.checked_at.asc())
            )
            first_history.checked_at = (
                datetime.now(timezone.utc) - timedelta(days=1)
            )
            db.commit()

        comparison = self.client.post(
            "/api/version-comparison",
            json={
                "mode": "systems",
                "selectedDate": (
                    date.today() - timedelta(days=1)
                ).isoformat(),
                "system_ids": [system_id],
            },
        )
        self.assertEqual(comparison.status_code, 200)
        comparison_row = comparison.get_json()[0]
        self.assertEqual(comparison_row["current_version"], "2.0.0")
        self.assertEqual(comparison_row["historical_version"], "1.0.0")
        self.assertEqual(comparison_row["current_status"], "sa")
        self.assertEqual(comparison_row["change"], "changed")

        process = self.client.post(
            "/api/processes",
            json={
                "process_name": "תהליך ידני",
                "system_ids": [system_id],
            },
        )
        self.assertEqual(process.status_code, 201)
        process_check = self.client.post(
            "/api/checks/processes",
            json={"process_ids": [process.get_json()["id"]]},
        )
        self.assertEqual(process_check.status_code, 200)
        self.assertEqual(
            process_check.get_json()[0]["results"][0]["status"],
            "sa",
        )

        version_row = next(
            row for row in self.client.get("/api/systems").get_json()
            if row["id"] == system_id
        )
        versions_excel = self.client.post(
            "/api/export/excel",
            json={"rows": [version_row]},
        )
        workbook = load_workbook(
            BytesIO(versions_excel.data),
            read_only=True,
        )
        export_row = list(
            workbook.active.iter_rows(min_row=2, values_only=True)
        )[0]
        self.assertEqual(export_row[3], "2.0.0")
        self.assertEqual(export_row[4], "SA")
        workbook.close()

        history_csv = self.client.post(
            "/api/export/history/csv",
            json={"rows": history},
        ).data.decode("utf-8-sig")
        self.assertIn("SA", history_csv)
        self.assertIn("Manual version updated", history_csv)

        comparison_csv = self.client.post(
            "/api/export/comparison/csv",
            json={"rows": [comparison_row]},
        ).data.decode("utf-8-sig")
        self.assertIn("SA", comparison_csv)
        self.assertIn("2.0.0", comparison_csv)


if __name__ == "__main__":
    unittest.main()
