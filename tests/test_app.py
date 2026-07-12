from __future__ import annotations

import shutil
import tempfile
import sys
import types
import unittest
from datetime import date, datetime, timedelta, timezone
from io import BytesIO
from pathlib import Path
from unittest.mock import patch

from cryptography.fernet import Fernet
from openpyxl import load_workbook
from PIL import Image
from sqlalchemy import select

from Backend import database
from Backend.app import create_app
from Backend.config import Config
from Backend.database import SessionLocal, get_session
from Backend.models import System, VersionCheckRun, VersionHistory
from Backend.services.export_service import ExportService, HISTORY_HEADERS, VERSION_HEADERS
from Backend.services.openshift_service import OpenShiftService
from Backend.services.result import CheckResult
from Backend.services.script_runner_service import ScriptRunnerService
from tools.seed_demo_data import load_demo_pod_results, seed_demo_data


TEST_ENCRYPTION_KEY = Fernet.generate_key().decode("ascii")
JAVASCRIPT_DIR = (
    Path(__file__).resolve().parents[1]
    / "Frontend"
    / "static"
    / "js"
)


def frontend_javascript_source() -> str:
    return "\n".join(
        path.read_text(encoding="utf-8")
        for path in sorted(JAVASCRIPT_DIR.glob("*.js"))
    )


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
            SCRIPTS_DIR = root / "scripts"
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

    def test_pages_load(self):
        for path in ("/", "/versions", "/processes", "/version-comparison", "/history", "/admin"):
            with self.subTest(path=path):
                self.assertEqual(self.client.get(path).status_code, 200)

    def test_favicon_assets_and_links_are_available_on_all_pages(self):
        expected_links = (
            "/static/img/favicon.ico",
            "/static/img/favicon-32x32.png",
            "/static/img/favicon-16x16.png",
            "/static/img/favicon-dark.ico",
            "/static/img/favicon-dark-32x32.png",
            "/static/img/favicon-dark-16x16.png",
            "/static/img/apple-touch-icon.png",
            "/static/site.webmanifest",
        )
        for path in ("/", "/versions", "/processes", "/version-comparison", "/history", "/admin"):
            html = self.client.get(path).get_data(as_text=True)
            with self.subTest(page=path):
                for asset_url in expected_links:
                    self.assertIn(asset_url, html)
                    asset_response = self.client.get(asset_url)
                    self.assertEqual(asset_response.status_code, 200)
                    asset_response.close()

        image_dir = (
            Path(__file__).resolve().parents[1]
            / "Frontend"
            / "static"
            / "img"
        )
        expected_sizes = {
            "favicon-16x16.png": (16, 16),
            "favicon-32x32.png": (32, 32),
            "favicon-dark-16x16.png": (16, 16),
            "favicon-dark-32x32.png": (32, 32),
            "unit-logo-light.png": (1080, 1067),
            "unit-logo-dark.png": (503, 496),
            "unit-icon-light.png": (512, 512),
            "unit-icon-dark.png": (512, 512),
            "apple-touch-icon.png": (180, 180),
            "atlas-icon-192.png": (192, 192),
            "atlas-icon-512.png": (512, 512),
            "atlas-icon-dark-192.png": (192, 192),
            "atlas-icon-dark-512.png": (512, 512),
        }
        for filename, expected_size in expected_sizes.items():
            with Image.open(image_dir / filename) as image:
                self.assertEqual(image.size, expected_size)
                if filename.endswith(".png"):
                    self.assertEqual(image.mode, "RGBA")
                    self.assertEqual(image.getpixel((0, 0))[3], 0)
        with Image.open(image_dir / "favicon.ico") as favicon:
            self.assertEqual(favicon.format, "ICO")
            self.assertTrue(
                {(16, 16), (32, 32), (48, 48)}.issubset(
                    favicon.info.get("sizes", set())
                )
            )
        with Image.open(image_dir / "favicon-dark.ico") as favicon:
            self.assertEqual(favicon.format, "ICO")

        with Image.open(image_dir / "unit-logo-dark.png") as dark_logo:
            dark_logo = dark_logo.convert("RGBA")
            text_top = int(dark_logo.height * 0.72)
            visible_text_pixels = [
                pixel
                for pixel in dark_logo.crop(
                    (0, text_top, dark_logo.width, dark_logo.height)
                ).getdata()
                if pixel[3] >= 245
            ]
            self.assertTrue(visible_text_pixels)
            self.assertGreater(
                min(
                    (pixel[0] + pixel[1] + pixel[2]) / 3
                    for pixel in visible_text_pixels
                ),
                220,
            )

    def test_requested_ui_controls_are_present(self):
        home_html = self.client.get("/").get_data(as_text=True)
        self.assertIn("img/unit-logo-light.png", home_html)
        self.assertIn("img/unit-logo-dark.png", home_html)
        self.assertNotIn("img/unit-logo-light.jpeg", home_html)
        self.assertNotIn("img/unit-logo-dark.jpeg", home_html)

        versions_html = self.client.get("/versions").get_data(as_text=True)
        self.assertNotIn('id="system-picker-trigger"', versions_html)
        self.assertNotIn('id="system-select-options"', versions_html)
        self.assertIn('id="check-progress"', versions_html)
        self.assertIn('id="cache-choice-dialog"', versions_html)
        self.assertIn('id="close-cache-dialog"', versions_html)
        self.assertIn('aria-label="סגור"', versions_html)
        self.assertIn(
            "המערכות נבדקו לאחרונה. האם להשתמש בתוצאות האחרונות או להריץ בדיקה חדשה?",
            versions_html,
        )
        javascript = frontend_javascript_source()
        self.assertIn("const hasProcessScope = processSystemIds.size > 0;", javascript)
        self.assertIn("return matchesProcess && matchesSearch;", javascript)
        self.assertIn(
            "run(currentScopePayload(), { clearSelection: true })",
            javascript,
        )
        # OpenShift systems are identified only by connection_type; demo
        # system names must not be hardcoded in production logic.
        self.assertNotIn('["SystemB_1", "SystemB_2"].includes', javascript)
        self.assertIn(
            'item.connection_type === "OPENSHIFT_PODS"',
            javascript,
        )
        self.assertIn(
            'class="pod-toggle pod-parent-toggle tag comparison-pod-toggle"',
            javascript,
        )
        self.assertIn(
            'class="pod-toggle pod-parent-toggle tag version-pod-toggle"',
            javascript,
        )
        self.assertIn("<span>${podResults.length} פודים</span>", javascript)
        self.assertIn("<span>${pods.length} פודים</span>", javascript)
        self.assertNotIn(
            "<span>${escapeHtml(item.system_name)} ${escapeHtml(item.subsystem_name",
            javascript,
        )
        self.assertGreaterEqual(
            javascript.count("<strong>${escapeHtml(item.system_name)}</strong>"),
            2,
        )
        self.assertIn('${expanded ? "▴" : "▾"}', javascript)
        self.assertNotIn(
            '${hasPods ? `<small>פודים (${podResults.length})</small>` : ""}',
            javascript,
        )
        self.assertIn("version-parent-checkbox", javascript)
        self.assertIn("version-pod-checkbox", javascript)
        self.assertIn('class="table-wrap pod-results-scroll"', javascript)
        self.assertEqual(
            javascript.count('class="table-wrap pod-results-scroll"'),
            2,
        )
        self.assertIn('class="process-pod-options"', javascript)
        self.assertIn("pod_selections: podSelections", javascript)
        self.assertIn('sessionStorage.setItem("atlas-pending-version-check"', javascript)
        self.assertIn('window.location.href = "/versions?autocheck=1";', javascript)
        self.assertIn('sessionStorage.getItem("atlas-pending-version-check")', javascript)
        self.assertIn("setProcessFormError(error.message)", javascript)
        self.assertIn("פודים (${podResults.length})", javascript)
        self.assertIn("פרטים / שגיאה", javascript)
        self.assertIn(
            "חלק מהמערכות נבדקו לאחרונה. האם להשתמש בתוצאות האחרונות עבורן ולבדוק רק את המערכות שלא נבדקו?",
            javascript,
        )
        self.assertIn("if (event.target === dialog) dialog.close();", javascript)
        self.assertIn('dialog.addEventListener("cancel", cancelChoice);', javascript)
        self.assertIn("if (decision === null) return;", javascript)

        processes_html = self.client.get("/processes").get_data(as_text=True)
        self.assertIn('id="export-processes-excel"', processes_html)
        self.assertIn('id="export-processes-pdf"', processes_html)
        self.assertIn('id="run-selected-processes"', processes_html)
        # The header checkbox was removed: the top "select all" / "clear
        # selection" links are the only bulk-selection controls.
        self.assertNotIn('id="select-visible-processes"', processes_html)
        self.assertIn('id="process-select-all"', processes_html)
        self.assertIn('id="process-clear-selection"', processes_html)
        self.assertIn('id="process-selection-summary"', processes_html)
        self.assertIn('class="panel process-controls-panel"', processes_html)
        self.assertIn(
            'class="panel table-panel process-table-panel"',
            processes_html,
        )
        self.assertIn('id="process-form-error"', processes_html)
        self.assertNotIn('href="/versions?process=', processes_html)
        self.assertIn(
            "filteredProcesses.forEach((process) => selectedProcessIds.add(process.id));",
            javascript,
        )
        self.assertIn("selectedProcessIds.clear();", javascript)

        history_html = self.client.get("/history").get_data(as_text=True)
        self.assertIn('id="export-history-excel"', history_html)
        self.assertIn('id="export-history-pdf"', history_html)

        comparison_html = self.client.get("/version-comparison").get_data(as_text=True)
        self.assertIn("השוואת גרסאות", comparison_html)
        self.assertIn('id="comparison-mode"', comparison_html)
        self.assertIn('id="run-comparison"', comparison_html)
        self.assertIn(
            'id="import-comparison-excel" class="button secondary">⇧ השוואה ע״י ייבוא Excel',
            comparison_html,
        )
        self.assertIn('href="/version-comparison"', comparison_html)
        selection_table = comparison_html.split('id="comparison-systems-table"', 1)[1].split("</table>", 1)[0]
        self.assertNotIn("גרסה נוכחית", selection_table)
        self.assertNotIn("זמן בדיקה", selection_table)
        self.assertIn("גרסה נוכחית", comparison_html.split('id="comparison-results-table"', 1)[1])
        self.assertIn("initVersionComparison", javascript)
        self.assertIn("/api/version-comparison", javascript)
        versions_check_button = (
            'id="run-checks" class="button primary large"'
        )
        processes_check_button = (
            'id="run-selected-processes" class="button primary large"'
        )
        self.assertIn(versions_check_button, versions_html)
        self.assertIn(processes_check_button, processes_html)
        self.assertIn('toast("הבדיקה התחילה", "success")', javascript)
        self.assertIn('toast("הבדיקה הסתיימה", "success")', javascript)
        self.assertIn(
            'toast("הבדיקה נכשלה עבור חלק מהמערכות", "error")',
            javascript,
        )
        self.assertIn('toast("הבדיקה נכשלה", "error")', javascript)
        self.assertIn(
            '["failed", "error", "missing", "not_checked"].includes',
            javascript,
        )

        admin_html = self.client.get("/admin").get_data(as_text=True)
        self.assertIn('id="toggle-admin-password"', admin_html)
        self.assertIn('aria-label="הצג סיסמה"', admin_html)
        self.assertIn('class="eye-slash"', admin_html)
        self.assertIn('value="MANUAL_VERSION"', admin_html)
        self.assertNotIn('value="EXTERNAL_SCRIPT"', admin_html)
        self.assertNotIn('data-connections="EXTERNAL_SCRIPT"', admin_html)
        self.assertNotIn('name="script_path"', admin_html)
        self.assertIn('name="manual_version"', admin_html)
        manual_dialog = admin_html.split(
            'id="manual-version-dialog"', 1
        )[1].split("</dialog>", 1)[0]
        self.assertIn("עדכון גרסה ידנית", manual_dialog)
        self.assertIn('id="manual-current-version"', manual_dialog)
        self.assertIn('name="new_version"', manual_dialog)
        self.assertIn('name="note"', manual_dialog)
        self.assertNotIn('name="system_name"', manual_dialog)
        self.assertNotIn('name="subsystem_name"', manual_dialog)
        self.assertNotIn('name="connection_type"', manual_dialog)
        self.assertNotIn('name="host"', manual_dialog)
        self.assertNotIn('name="username"', manual_dialog)
        self.assertNotIn('name="password"', manual_dialog)
        self.assertNotIn('name="command"', manual_dialog)
        self.assertNotIn('name="parser_type"', manual_dialog)
        self.assertNotIn('name="is_active"', manual_dialog)

    def test_background_run_tracking_ui_is_present(self):
        versions_html = self.client.get("/versions").get_data(as_text=True)
        comparison_html = self.client.get(
            "/version-comparison"
        ).get_data(as_text=True)
        history_html = self.client.get("/history").get_data(as_text=True)
        # The global progress pill lives in the shared shell, so it exists on
        # every page and can follow a background run after navigation.
        for html in (versions_html, comparison_html, history_html):
            self.assertIn('id="global-run-pill"', html)
            self.assertIn('id="global-run-bar"', html)
            self.assertIn('id="global-run-percent"', html)
        # The comparison page has its own in-page progress bar with percent,
        # replacing the previous full-page spinner.
        self.assertIn('id="comparison-progress"', comparison_html)
        self.assertIn('id="comparison-progress-bar"', comparison_html)
        self.assertIn('id="comparison-progress-percent"', comparison_html)

        javascript = frontend_javascript_source()
        self.assertIn('"atlas-active-run"', javascript)
        self.assertIn("/api/version-comparison/runs", javascript)
        self.assertIn("/api/version-comparison/import/runs", javascript)
        self.assertIn("registerRunPage", javascript)
        self.assertIn("startTrackedRun", javascript)
        self.assertIn("initRunTracker", javascript)
        self.assertIn("doneNotified", javascript)
        # The comparison flow no longer wraps the request in the full-page
        # spinner overlay.
        self.assertNotIn('withLoader(() =>\n        api("/api/version-comparison"', javascript)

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
                self.base_payload("SCRIPT", "EXTERNAL_SCRIPT"),
                "עבור סקריפט חיצוני חובה",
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
                if payload["connection_type"] == "EXTERNAL_SCRIPT":
                    self.assertNotIn("script_path", response.get_json()["error"])
                else:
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
                **self.base_payload("סקריפט תקין", "EXTERNAL_SCRIPT"),
                "script_path": "SystemA.py",
            },
            {
                **self.base_payload("ידני תקין", "MANUAL_VERSION"),
                "manual_version": "4.2.0",
            },
        )
        for payload in valid_cases:
            with self.subTest(connection_type=payload["connection_type"]):
                expected_status = (
                    400
                    if payload["connection_type"] == "EXTERNAL_SCRIPT"
                    else 201
                )
                self.assertEqual(
                    self.client.post("/api/systems", json=payload).status_code,
                    expected_status,
                )

    def test_optional_system_columns_are_nullable(self):
        optional_columns = {
            "host", "url", "local_path", "namespace", "username", "password",
            "token", "command", "parser_type", "latest_version",
            "last_checked_at", "script_path", "description",
            "manual_version",
        }
        with database.engine.connect() as connection:
            table_info = connection.exec_driver_sql(
                "PRAGMA table_info(systems)"
            ).fetchall()
        nullability = {row[1]: row[3] == 0 for row in table_info}
        self.assertTrue(all(nullability[name] for name in optional_columns))

    def test_process_mutations_require_admin(self):
        requests = (
            ("post", "/api/processes", {"process_name": "חסום", "system_ids": []}),
            ("put", "/api/processes/1", {"process_name": "חסום", "system_ids": []}),
            ("post", "/api/processes/1/duplicate", None),
            ("delete", "/api/processes/1", None),
        )
        for method, path, payload in requests:
            with self.subTest(path=path):
                response = getattr(self.client, method)(path, json=payload)
                self.assertEqual(response.status_code, 401)
        self.assertEqual(self.client.get("/api/scripts").status_code, 404)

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

    def test_openshift_empty_command_uses_package_then_pom_fallbacks(self):
        pods = [
            types.SimpleNamespace(metadata=types.SimpleNamespace(name="package-pod")),
            types.SimpleNamespace(metadata=types.SimpleNamespace(name="pom-pod")),
            types.SimpleNamespace(metadata=types.SimpleNamespace(name="missing-pod")),
        ]
        calls = []
        outputs = {
            ("package-pod", "cat /usr/src/app/package.json"): "{'version': '1.2.3'}",
            ("pom-pod", "cat /pom.xml"): "<project><version>2.3.4</version></project>",
        }

        class FakeConfiguration:
            def __init__(self):
                self.host = None
                self.verify_ssl = None
                self.api_key = None
                self.connection_pool_maxsize = None

        class FakeApiClient:
            def __init__(self, _configuration):
                pass

        class FakeCoreV1Api:
            def __init__(self, _api_client):
                pass

            def list_namespaced_pod(self, namespace, _request_timeout):
                self.namespace = namespace
                return types.SimpleNamespace(items=pods)

            def connect_get_namespaced_pod_exec(self):
                pass

        def fake_stream(_connect, name, namespace, command, **_kwargs):
            self.assertEqual(namespace, "demo")
            shell_command = command[-1]
            calls.append((name, shell_command))
            key = (name, shell_command)
            if key not in outputs:
                raise RuntimeError("not found")
            return outputs[key]

        fake_client = types.SimpleNamespace(
            Configuration=FakeConfiguration,
            ApiClient=FakeApiClient,
            CoreV1Api=FakeCoreV1Api,
        )
        fake_stream_module = types.SimpleNamespace(stream=fake_stream)
        system = types.SimpleNamespace(
            host="https://openshift.local",
            url=None,
            ssl_verify=True,
            token="token",
            namespace="demo",
            selected_pods=None,
            command=None,
            parser_type=None,
        )

        with patch.dict(
            sys.modules,
            {
                "kubernetes": types.SimpleNamespace(client=fake_client),
                "kubernetes.client": fake_client,
                "kubernetes.stream": fake_stream_module,
            },
        ):
            result = OpenShiftService(timeout=5).check(system)

        self.assertEqual(result.status, "partial")
        self.assertEqual(
            calls,
            [
                ("package-pod", "cat /usr/src/app/package.json"),
                ("pom-pod", "cat /usr/src/app/package.json"),
                ("pom-pod", "cat /pom.xml"),
                ("missing-pod", "cat /usr/src/app/package.json"),
                ("missing-pod", "cat /pom.xml"),
            ],
        )
        self.assertEqual(result.pod_results[0]["version"], "1.2.3")
        self.assertEqual(result.pod_results[0]["source"], "package.json")
        self.assertEqual(result.pod_results[1]["version"], "2.3.4")
        self.assertEqual(result.pod_results[1]["source"], "pom.xml")
        self.assertEqual(result.pod_results[2]["version"], None)
        self.assertEqual(result.pod_results[2]["status"], "error")
        self.assertEqual(result.pod_results[2]["message"], "version not found")

    def test_openshift_custom_command_fallbacks_continue_until_version_found(self):
        pods = [
            types.SimpleNamespace(metadata=types.SimpleNamespace(name="custom-pod")),
        ]
        calls = []
        outputs = {
            ("custom-pod", "cat /tmp/no-version.txt"): "ready but no release",
            ("custom-pod", "cat /app/version.txt"): "release=v3.4.5",
        }

        class FakeConfiguration:
            pass

        class FakeApiClient:
            def __init__(self, _configuration):
                pass

        class FakeCoreV1Api:
            def __init__(self, _api_client):
                pass

            def list_namespaced_pod(self, namespace, _request_timeout):
                return types.SimpleNamespace(items=pods)

            def connect_get_namespaced_pod_exec(self):
                pass

        def fake_stream(_connect, name, namespace, command, **_kwargs):
            shell_command = command[-1]
            calls.append((name, shell_command))
            key = (name, shell_command)
            if key not in outputs:
                raise RuntimeError("not found")
            return outputs[key]

        fake_client = types.SimpleNamespace(
            Configuration=FakeConfiguration,
            ApiClient=FakeApiClient,
            CoreV1Api=FakeCoreV1Api,
        )
        fake_stream_module = types.SimpleNamespace(stream=fake_stream)
        system = types.SimpleNamespace(
            host="https://openshift.local",
            url=None,
            ssl_verify=True,
            token="token",
            namespace="demo",
            selected_pods=None,
            command="cat /tmp/no-version.txt\ncat /app/version.txt",
            parser_type=None,
        )

        with patch.dict(
            sys.modules,
            {
                "kubernetes": types.SimpleNamespace(client=fake_client),
                "kubernetes.client": fake_client,
                "kubernetes.stream": fake_stream_module,
            },
        ):
            result = OpenShiftService(timeout=5).check(system)

        self.assertEqual(result.status, "success")
        self.assertEqual(
            calls,
            [
                ("custom-pod", "cat /tmp/no-version.txt"),
                ("custom-pod", "cat /app/version.txt"),
            ],
        )
        self.assertEqual(result.pod_results[0]["version"], "3.4.5")
        self.assertEqual(result.pod_results[0]["source"], "cat /app/version.txt")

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
            patch(
                "Backend.services.script_runner_service.ScriptRunnerService.check"
            ) as script_check,
        ):
            checked = self.client.post(
                "/api/checks",
                json={"system_ids": [system_id], "use_cache": False},
            )
            ssh_check.assert_not_called()
            url_check.assert_not_called()
            openshift_check.assert_not_called()
            script_check.assert_not_called()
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

    def test_failed_system_does_not_stop_full_run(self):
        self.login()
        valid_id, _ = self.create_local_system("מערכת תקינה")
        invalid_payload = {
            **self.base_payload("מערכת נכשלת", "LOCAL_FOLDER_VERSION"),
            "local_path": str(Path(self.temp_dir.name) / "missing-folder"),
        }
        invalid_id = self.client.post(
            "/api/systems", json=invalid_payload
        ).get_json()["id"]

        response = self.client.post(
            "/api/checks", json={"system_ids": [valid_id, invalid_id]}
        )
        self.assertEqual(response.status_code, 200)
        results = response.get_json()
        self.assertEqual(len(results), 2)
        self.assertEqual(
            {result["status"] for result in results},
            {"success", "failed"},
        )
        self.assertEqual(len(self.client.get("/api/history").get_json()), 2)
        self.assertEqual(self.client.get("/api/runs").get_json()[0]["status"], "partial")

    def test_selected_system_cache_and_fresh_bypass(self):
        self.login()
        system_id, version_root = self.create_local_system("מערכת מטמון")
        first = self.client.post(
            "/api/checks",
            json={"system_ids": [system_id], "use_cache": False},
        ).get_json()[0]
        self.assertFalse(first["cached"])
        self.assertEqual(len(self.client.get("/api/history").get_json()), 1)
        self.assertEqual(len(self.client.get("/api/runs").get_json()), 1)

        for version_directory in version_root.iterdir():
            version_directory.rmdir()
        version_root.rmdir()
        preview = self.client.post(
            "/api/checks/preview", json={"system_ids": [system_id]}
        ).get_json()
        self.assertEqual(preview["recent_count"], 1)
        self.assertEqual(preview["uncached_count"], 0)

        cached = self.client.post(
            "/api/checks/cached",
            json={"system_ids": [system_id]},
        ).get_json()[0]
        self.assertTrue(cached["cached"])
        self.assertEqual(cached["version"], "1.10.0")
        self.assertEqual(cached["status"], "success")
        self.assertIsNone(cached["execution_id"])
        self.assertEqual(len(self.client.get("/api/history").get_json()), 1)
        self.assertEqual(len(self.client.get("/api/runs").get_json()), 1)

        (version_root / "2.0.0").mkdir(parents=True)
        fresh = self.client.post(
            "/api/checks",
            json={"system_ids": [system_id], "use_cache": False},
        ).get_json()[0]
        self.assertFalse(fresh["cached"])
        self.assertEqual(fresh["version"], "2.0.0")
        self.assertEqual(len(self.client.get("/api/history").get_json()), 2)
        self.assertEqual(len(self.client.get("/api/runs").get_json()), 2)

    def test_process_check_supports_cache(self):
        self.login()
        system_id, _ = self.create_local_system("מערכת תהליך מטמון")
        process = self.client.post(
            "/api/processes",
            json={"process_name": "תהליך מטמון", "system_ids": [system_id]},
        ).get_json()
        self.client.post(
            "/api/checks",
            json={"process_id": process["id"], "use_cache": False},
        )
        cached = self.client.post(
            "/api/checks",
            json={"process_id": process["id"], "use_cache": True},
        ).get_json()[0]
        self.assertTrue(cached["cached"])
        self.assertEqual(len(self.client.get("/api/history").get_json()), 1)
        runs = self.client.get("/api/runs").get_json()
        self.assertEqual(len(runs), 1)
        self.assertTrue(all(run["process_id"] == process["id"] for run in runs))

        fresh = self.client.post(
            "/api/checks",
            json={"process_id": process["id"], "use_cache": False},
        ).get_json()[0]
        self.assertFalse(fresh["cached"])
        self.assertEqual(len(self.client.get("/api/history").get_json()), 2)
        self.assertEqual(len(self.client.get("/api/runs").get_json()), 2)

    def test_mixed_process_uses_cache_only_for_recent_systems(self):
        self.login()
        recent_id, _ = self.create_local_system("מעורבת אחרונה")
        uncached_id, _ = self.create_local_system("מעורבת חדשה")
        process = self.client.post(
            "/api/processes",
            json={
                "process_name": "תהליך מעורב",
                "system_ids": [recent_id, uncached_id],
            },
        ).get_json()

        self.client.post(
            "/api/checks",
            json={"system_ids": [recent_id], "use_cache": False},
        )
        history_before = self.client.get("/api/history").get_json()
        runs_before = self.client.get("/api/runs").get_json()
        self.assertEqual(len(history_before), 1)
        self.assertEqual(len(runs_before), 1)

        preview = self.client.post(
            "/api/checks/preview", json={"process_id": process["id"]}
        ).get_json()
        self.assertEqual(preview["recent_system_ids"], [recent_id])
        self.assertEqual(preview["uncached_system_ids"], [uncached_id])
        self.assertEqual(preview["recent_count"], 1)
        self.assertEqual(preview["uncached_count"], 1)

        cached_results = self.client.post(
            "/api/checks/cached",
            json={
                "process_id": process["id"],
                "system_ids": preview["recent_system_ids"],
            },
        ).get_json()
        self.assertEqual([item["id"] for item in cached_results], [recent_id])
        self.assertTrue(cached_results[0]["cached"])

        started = self.client.post(
            "/api/checks/runs",
            json={
                "process_id": process["id"],
                "system_ids": preview["uncached_system_ids"],
            },
        ).get_json()
        self.assertEqual(started["total"], 1)
        new_response = self.client.post(
            f"/api/checks/runs/{started['run_id']}/systems/{uncached_id}",
            json={},
        ).get_json()
        self.client.post(
            f"/api/checks/runs/{started['run_id']}/finish"
        )
        new_result = new_response["result"]
        self.assertFalse(new_result["cached"])

        combined_results = cached_results + [new_result]
        self.assertEqual(
            {item["id"] for item in combined_results},
            {recent_id, uncached_id},
        )
        history_after = self.client.get("/api/history").get_json()
        runs_after = self.client.get("/api/runs").get_json()
        self.assertEqual(len(history_after), 2)
        self.assertEqual(len(runs_after), 2)
        history_count_by_system = {
            system_id: sum(
                item["system_id"] == system_id for item in history_after
            )
            for system_id in (recent_id, uncached_id)
        }
        self.assertEqual(history_count_by_system[recent_id], 1)
        self.assertEqual(history_count_by_system[uncached_id], 1)

    def test_cache_preview_only_is_read_only_like_modal_dismissal(self):
        self.login()
        recent_id, _ = self.create_local_system("ביטול אחרונה")
        uncached_id, _ = self.create_local_system("ביטול חדשה")
        self.client.post(
            "/api/checks", json={"system_ids": [recent_id]}
        )
        history_count = len(self.client.get("/api/history").get_json())
        run_count = len(self.client.get("/api/runs").get_json())

        preview = self.client.post(
            "/api/checks/preview",
            json={"system_ids": [recent_id, uncached_id]},
        ).get_json()
        self.assertEqual(preview["recent_count"], 1)
        self.assertEqual(preview["uncached_count"], 1)
        self.assertEqual(
            len(self.client.get("/api/history").get_json()),
            history_count,
        )
        self.assertEqual(
            len(self.client.get("/api/runs").get_json()),
            run_count,
        )

    def test_sequential_check_endpoints_track_one_full_run(self):
        self.login()
        first_id, _ = self.create_local_system("עוקבת ראשונה")
        second_id, _ = self.create_local_system("עוקבת שנייה")
        payload = {"system_ids": [first_id, second_id]}
        preview = self.client.post(
            "/api/checks/preview", json=payload
        ).get_json()
        self.assertEqual(preview["total"], 2)
        self.assertEqual(preview["recent_count"], 0)
        self.assertEqual(preview["uncached_count"], 2)
        self.assertEqual(preview["cache_window_seconds"], 20)

        started = self.client.post(
            "/api/checks/runs", json=payload
        ).get_json()
        run_id = started["run_id"]
        first = self.client.post(
            f"/api/checks/runs/{run_id}/systems/{first_id}",
            json={"use_cache": False},
        ).get_json()
        self.assertEqual(first["progress"], {"completed": 1, "total": 2})
        second = self.client.post(
            f"/api/checks/runs/{run_id}/systems/{second_id}",
            json={"use_cache": False},
        ).get_json()
        self.assertEqual(second["progress"], {"completed": 2, "total": 2})
        finished = self.client.post(
            f"/api/checks/runs/{run_id}/finish"
        ).get_json()
        self.assertEqual(finished["status"], "success")
        self.assertEqual(finished["completed"], 2)
        self.assertEqual(finished["total"], 2)

    def test_check_run_status_endpoint_tracks_live_progress(self):
        self.login()
        first_id, _ = self.create_local_system("סטטוס ראשונה")
        second_id, _ = self.create_local_system("סטטוס שנייה")
        started = self.client.post(
            "/api/checks/runs", json={"system_ids": [first_id, second_id]}
        ).get_json()
        run_id = started["run_id"]

        status = self.client.get(f"/api/checks/runs/{run_id}").get_json()
        self.assertTrue(status["active"])
        self.assertEqual(status["kind"], "versions")
        self.assertEqual(status["status"], "running")
        self.assertEqual(status["completed"], 0)
        self.assertEqual(status["total"], 2)
        self.assertEqual(status["in_progress"], 0)
        self.assertEqual(
            [item["id"] for item in status["remaining_systems"]],
            [first_id, second_id],
        )
        self.assertEqual(
            status["remaining_systems"][0]["system_name"], "סטטוס ראשונה"
        )

        self.client.post(
            f"/api/checks/runs/{run_id}/systems/{first_id}", json={}
        )
        status = self.client.get(f"/api/checks/runs/{run_id}").get_json()
        self.assertEqual(status["completed"], 1)
        self.assertEqual(
            [item["id"] for item in status["remaining_systems"]],
            [second_id],
        )

        self.client.post(
            f"/api/checks/runs/{run_id}/systems/{second_id}", json={}
        )
        self.client.post(f"/api/checks/runs/{run_id}/finish")
        finished_status = self.client.get(f"/api/checks/runs/{run_id}")
        self.assertEqual(finished_status.status_code, 200)
        status = finished_status.get_json()
        self.assertFalse(status["active"])
        self.assertEqual(status["status"], "success")
        self.assertTrue(status["finished"])

        # Unknown run ids report 404 so a stale client state can be cleared.
        self.assertEqual(
            self.client.get("/api/checks/runs/999999").status_code, 404
        )

    def test_check_run_reports_pod_counts_and_completed_ids(self):
        seed_demo_data(self.app)
        self.login()
        local_id, _ = self.create_local_system("מערכת ללא פודים")
        systems = self.client.get("/api/systems").get_json()
        system_b1 = next(
            system for system in systems
            if system["system_name"] == "SystemB_1"
        )
        pod_names = [pod["name"] for pod in system_b1["pod_results"]]
        self.assertGreater(len(pod_names), 1)

        # The start-run response exposes the expected pod count per system,
        # so the client can weight its progress bar by pods.
        started = self.client.post(
            "/api/checks/runs",
            json={"system_ids": [local_id, system_b1["id"]]},
        ).get_json()
        counts = {item["id"]: item["pod_count"] for item in started["systems"]}
        self.assertEqual(counts[local_id], 0)
        self.assertEqual(counts[system_b1["id"]], len(pod_names))

        # The live status lists which systems completed, so a resumed client
        # can rebuild the pod-weighted progress from real data.
        run_id = started["run_id"]
        status = self.client.get(f"/api/checks/runs/{run_id}").get_json()
        self.assertEqual(status["completed_ids"], [])
        self.client.post(
            f"/api/checks/runs/{run_id}/systems/{local_id}", json={}
        )
        status = self.client.get(f"/api/checks/runs/{run_id}").get_json()
        self.assertEqual(status["completed_ids"], [local_id])

        # A pod-scoped run counts only the selected pods.
        scoped = self.client.post(
            "/api/checks/runs",
            json={
                "system_ids": [system_b1["id"]],
                "pod_selections": {str(system_b1["id"]): pod_names[:2]},
            },
        ).get_json()
        self.assertEqual(scoped["systems"][0]["pod_count"], 2)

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

    def test_check_version_row_actions_and_pod_progress_wiring(self):
        javascript = frontend_javascript_source()
        # The versions row action is now "check version" with a play glyph
        # instead of the old refresh button.
        self.assertIn(
            'class="button secondary small check-system-version"', javascript
        )
        self.assertIn("▷ בדיקת גרסה", javascript)
        self.assertNotIn("↻ רענן</button>", javascript)
        self.assertIn(
            'event.target.closest(".check-system-version")', javascript
        )
        # The processes actions column exposes the same button and runs only
        # that process through the existing pending-check flow.
        self.assertIn(
            'class="button secondary small check-process"', javascript
        )
        self.assertIn('action.classList.contains("check-process")', javascript)
        self.assertIn("aggregateProcessPayload([id])", javascript)
        self.assertIn("atlas-pending-version-check", javascript)
        # The toolbar "refresh all" action is untouched.
        versions_html = self.client.get("/versions").get_data(as_text=True)
        self.assertIn("↻ רענן הכל", versions_html)
        # The shared tracker weights progress by pods and simulates in-flight
        # progress that is stopped on completion, failure and staleness.
        self.assertIn("buildRunWeights", javascript)
        self.assertIn("createPodProgressSimulator", javascript)
        self.assertIn("stopPodSimulation", javascript)
        self.assertIn("completed_ids", javascript)
        self.assertIn("SIMULATION_CAP_RATIO = 0.95", javascript)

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

    def test_version_run_and_history_snapshots(self):
        self.login()
        system_id, version_root = self.create_local_system("שם מקורי")
        process = self.client.post(
            "/api/processes",
            json={"process_name": "בדיקת תהליך", "system_ids": [system_id]},
        ).get_json()
        result = self.client.post(
            "/api/checks", json={"process_id": process["id"], "notes": "בדיקה"}
        ).get_json()[0]
        self.assertGreater(result["execution_id"], 0)
        self.assertGreaterEqual(result["duration_ms"], 0)

        runs = self.client.get("/api/runs").get_json()
        self.assertEqual(len(runs), 1)
        self.assertEqual(runs[0]["id"], result["execution_id"])
        self.assertEqual(runs[0]["status"], "success")
        self.assertIsNotNone(runs[0]["finished_at"])

        renamed_payload = {
            **self.base_payload("שם חדש", "LOCAL_FOLDER_VERSION"),
            "local_path": str(version_root),
        }
        self.client.put(f"/api/systems/{system_id}", json=renamed_payload)
        self.client.delete(f"/api/systems/{system_id}")
        history = self.client.get("/api/history").get_json()
        self.assertEqual(len(history), 1)
        self.assertEqual(history[0]["system_name"], "שם מקורי")
        self.assertEqual(history[0]["subsystem_name"], "שרת 01")
        self.assertEqual(history[0]["connection_type"], "LOCAL_FOLDER_VERSION")
        self.assertEqual(history[0]["execution_id"], result["execution_id"])

    def test_check_timestamps_are_utc_iso_and_reload_consistent(self):
        self.login()
        system_id, _version_root = self.create_local_system("timezone check")
        result = self.client.post(
            "/api/checks", json={"system_ids": [system_id]}
        ).get_json()[0]
        self.assertTrue(result["last_checked_at"].endswith("Z"))

        reloaded = self.client.get("/api/systems").get_json()
        system = next(item for item in reloaded if item["id"] == system_id)
        self.assertTrue(system["last_checked_at"].endswith("Z"))

        original_instant = datetime.fromisoformat(
            result["last_checked_at"].replace("Z", "+00:00")
        )
        reloaded_instant = datetime.fromisoformat(
            system["last_checked_at"].replace("Z", "+00:00")
        )
        self.assertEqual(original_instant.tzinfo, timezone.utc)
        self.assertEqual(reloaded_instant.tzinfo, timezone.utc)
        self.assertEqual(original_instant, reloaded_instant)

        history = self.client.get("/api/history").get_json()
        self.assertTrue(history[0]["checked_at"].endswith("Z"))

        comparison = self.client.post(
            "/api/version-comparison",
            json={
                "mode": "systems",
                "selectedDate": history[0]["checked_at"][:10],
                "system_ids": [system_id],
            },
        ).get_json()[0]
        self.assertTrue(comparison["current_checked_at"].endswith("Z"))
        self.assertTrue(comparison["historical_checked_at"].endswith("Z"))

    def test_export_dates_are_displayed_in_israel_timezone(self):
        self.assertEqual(
            ExportService._format_date("2026-06-30T12:09:00Z"),
            "30/06/2026 15:09",
        )
        self.assertEqual(
            ExportService._format_date("2026-06-30T12:09:00"),
            "30/06/2026 15:09",
        )

    def test_frontend_formats_dates_in_israel_timezone(self):
        script = frontend_javascript_source()
        self.assertIn('timeZone: "Asia/Jerusalem"', script)
        self.assertIn("normalizeTimestamp", script)

    def test_process_duplicate_still_works_and_preserves_order(self):
        self.login()
        first_id, _ = self.create_local_system("ראשון")
        second_id, _ = self.create_local_system("שני")
        process = self.client.post(
            "/api/processes",
            json={
                "process_name": "תהליך בדיקה",
                "system_ids": [second_id, first_id],
            },
        ).get_json()
        duplicate = self.client.post(
            f"/api/processes/{process['id']}/duplicate"
        ).get_json()
        self.assertIn("עותק", duplicate["process_name"])
        self.assertEqual(duplicate["system_ids"], [second_id, first_id])

    def test_demo_seed_is_idempotent(self):
        first = seed_demo_data(self.app)
        second = seed_demo_data(self.app)
        self.assertEqual(first, second)
        self.assertEqual(first["systems"], 6)
        self.assertEqual(first["processes"], 3)
        self.assertEqual(
            first["pods"],
            sum(
                len(pods)
                for pods in load_demo_pod_results().values()
            ),
        )
        system_names = {
            system["system_name"]
            for system in self.client.get("/api/systems").get_json()
        }
        self.assertEqual(
            system_names,
            {"SystemA", "SystemB_1", "SystemB_2", "SystemC", "SystemD", "Five"},
        )
        systems = self.client.get("/api/systems").get_json()
        system_b1 = next(
            system for system in systems
            if system["system_name"] == "SystemB_1"
        )
        system_b2 = next(
            system for system in systems
            if system["system_name"] == "SystemB_2"
        )
        system_a = next(
            system for system in systems
            if system["system_name"] == "SystemA"
        )
        self.assertEqual(system_b1["subsystem_name"], "namespace_B_1")
        self.assertEqual(system_b1["last_status"], "partial")
        demo_pods = load_demo_pod_results()
        self.assertEqual(
            len(system_b1["pod_results"]),
            len(demo_pods["SystemB_1"]),
        )
        scheduler = next(
            pod for pod in system_b1["pod_results"]
            if pod["name"] == "orders-scheduler-91ab"
        )
        self.assertEqual(
            scheduler["message"],
            "Demo timeout while reading package metadata",
        )
        self.assertEqual(system_b2["subsystem_name"], "namespace_B_2")
        self.assertEqual(
            len(system_b2["pod_results"]),
            len(demo_pods["SystemB_2"]),
        )
        self.assertNotIn("pod_results", system_a)
        reset_script = (
            Path(__file__).resolve().parents[1]
            / "tools"
            / "reset_dev_db.ps1"
        ).read_text(encoding="utf-8")
        self.assertIn("demo_pod_results.json", reset_script)
        self.assertIn(
            "Remove-Item -LiteralPath $resolvedDemoResults -Force",
            reset_script,
        )

    def test_process_excel_and_pdf_exports(self):
        seed_demo_data(self.app)
        processes = self.client.get("/api/processes").get_json()
        excel = self.client.post(
            "/api/export/processes/excel", json={"rows": processes}
        )
        self.assertEqual(excel.status_code, 200)
        self.assertIn("spreadsheetml", excel.content_type)
        self.assertGreater(len(excel.data), 1000)

        pdf = self.client.post(
            "/api/export/processes/pdf", json={"rows": processes}
        )
        self.assertEqual(pdf.status_code, 200)
        self.assertEqual(pdf.content_type, "application/pdf")
        self.assertGreater(len(pdf.data), 1000)

    def test_versions_exports_use_only_supplied_filtered_rows(self):
        seed_demo_data(self.app)
        selected = self.client.get("/api/systems").get_json()[:1]

        excel = self.client.post(
            "/api/export/excel", json={"rows": selected}
        )
        self.assertEqual(excel.status_code, 200)
        workbook = load_workbook(BytesIO(excel.data), read_only=True)
        self.assertEqual(workbook.active.max_row, 2)

        pdf = self.client.post(
            "/api/export/pdf", json={"rows": selected}
        )
        self.assertEqual(pdf.status_code, 200)
        self.assertEqual(pdf.content_type, "application/pdf")
        self.assertGreater(len(pdf.data), 1000)

    def test_versions_exports_expand_openshift_parent_to_pod_rows(self):
        seed_demo_data(self.app)
        system_b1 = next(
            system for system in self.client.get("/api/systems").get_json()
            if system["system_name"] == "SystemB_1"
        )

        excel = self.client.post(
            "/api/export/excel", json={"rows": [system_b1]}
        )
        self.assertEqual(excel.status_code, 200)
        workbook = load_workbook(BytesIO(excel.data), read_only=True)
        sheet = workbook.active
        self.assertEqual(
            [cell.value for cell in next(sheet.iter_rows(max_row=1))],
            VERSION_HEADERS,
        )
        rows = list(sheet.iter_rows(min_row=2, values_only=True))
        self.assertEqual(len(rows), len(system_b1["pod_results"]))
        self.assertEqual(rows[0][0], "SystemB_1")
        self.assertEqual(rows[0][1], "namespace_B_1")
        self.assertEqual(rows[0][2], "orders-api-7f4c")
        self.assertEqual(rows[0][3], "2.4.1")
        self.assertEqual(rows[0][4], "הצלחה")
        workbook.close()

        csv_response = self.client.post(
            "/api/export/csv", json={"rows": [system_b1]}
        )
        self.assertEqual(csv_response.status_code, 200)
        self.assertIn("Pod Name", csv_response.data.decode("utf-8-sig"))
        self.assertIn("orders-api-7f4c", csv_response.data.decode("utf-8-sig"))

    def test_process_pod_selections_are_preserved_and_displayed(self):
        seed_demo_data(self.app)
        self.login()
        systems = self.client.get("/api/systems").get_json()
        system_b1 = next(
            system for system in systems
            if system["system_name"] == "SystemB_1"
        )
        system_id = system_b1["id"]
        pod_names = [pod["name"] for pod in system_b1["pod_results"]]

        one = self.client.post(
            "/api/processes",
            json={
                "process_name": "one pod process",
                "system_ids": [system_id],
                "pod_selections": {str(system_id): [pod_names[0]]},
            },
        )
        self.assertEqual(one.status_code, 201)
        one_payload = one.get_json()
        self.assertEqual(
            one_payload["pod_selections"],
            {str(system_id): [pod_names[0]]},
        )
        self.assertEqual(
            one_payload["linked_system_labels"],
            [f"SystemB_1 namespace_B_1 / {pod_names[0]}"],
        )
        self.assertNotIn(pod_names[1], one_payload["linked_system_labels"][0])

        multiple = self.client.post(
            "/api/processes",
            json={
                "process_name": "multi pod process",
                "system_ids": [system_id],
                "pod_selections": {str(system_id): pod_names[:2]},
            },
        )
        self.assertEqual(multiple.status_code, 201)
        self.assertEqual(
            multiple.get_json()["pod_selections"],
            {str(system_id): pod_names[:2]},
        )

        all_pods = self.client.post(
            "/api/processes",
            json={
                "process_name": "all pods process",
                "system_ids": [system_id],
                "pod_selections": {str(system_id): pod_names},
            },
        )
        self.assertEqual(all_pods.status_code, 201)
        self.assertEqual(
            all_pods.get_json()["pod_selections"],
            {str(system_id): pod_names},
        )

        updated = self.client.put(
            f"/api/processes/{one_payload['id']}",
            json={
                "process_name": "one pod process edited",
                "system_ids": [system_id],
                "pod_selections": {str(system_id): [pod_names[2]]},
            },
        )
        self.assertEqual(updated.status_code, 200)
        self.assertEqual(
            updated.get_json()["pod_selections"],
            {str(system_id): [pod_names[2]]},
        )

        old_style = self.client.post(
            "/api/processes",
            json={
                "process_name": "old parent process",
                "system_ids": [system_id],
                "pod_selections": {},
            },
        )
        self.assertEqual(old_style.status_code, 201)
        self.assertEqual(old_style.get_json()["pod_selections"], {})
        self.assertEqual(
            old_style.get_json()["linked_system_labels"],
            ["SystemB_1 namespace_B_1"],
        )

    def test_manual_pod_selection_payload_filters_cached_results(self):
        seed_demo_data(self.app)
        systems = self.client.get("/api/systems").get_json()
        system_b1 = next(
            system for system in systems
            if system["system_name"] == "SystemB_1"
        )
        selected_pods = ["orders-api-7f4c", "orders-worker-5a21"]
        response = self.client.post(
            "/api/checks/cached",
            json={
                "system_ids": [system_b1["id"]],
                "pod_selections": {str(system_b1["id"]): selected_pods},
            },
        )
        self.assertEqual(response.status_code, 200)
        result = response.get_json()[0]
        self.assertEqual(
            [pod["name"] for pod in result["pod_results"]],
            selected_pods,
        )

        invalid = self.client.post(
            "/api/checks/preview",
            json={
                "system_ids": [system_b1["id"]],
                "pod_selections": {str(system_b1["id"]): ["missing-pod"]},
            },
        )
        self.assertEqual(invalid.status_code, 400)

    def test_multiple_selected_process_checks_endpoint(self):
        self.login()
        first_id, _ = self.create_local_system("process batch first")
        second_id, _ = self.create_local_system("process batch second")
        first_process = self.client.post(
            "/api/processes",
            json={"process_name": "batch process A", "system_ids": [first_id]},
        ).get_json()
        second_process = self.client.post(
            "/api/processes",
            json={"process_name": "batch process B", "system_ids": [second_id]},
        ).get_json()

        response = self.client.post(
            "/api/checks/processes",
            json={"process_ids": [first_process["id"], second_process["id"]]},
        )
        self.assertEqual(response.status_code, 200)
        payload = response.get_json()
        self.assertEqual(
            [item["process_id"] for item in payload],
            [first_process["id"], second_process["id"]],
        )
        self.assertEqual(
            {item["results"][0]["id"] for item in payload},
            {first_id, second_id},
        )

    def test_process_check_preserves_specific_pod_selection(self):
        seed_demo_data(self.app)
        self.login()
        system_b1 = next(
            system for system in self.client.get("/api/systems").get_json()
            if system["system_name"] == "SystemB_1"
        )
        process = self.client.post(
            "/api/processes",
            json={
                "process_name": "single selected pod check",
                "system_ids": [system_b1["id"]],
                "pod_selections": {str(system_b1["id"]): ["orders-api-7f4c"]},
            },
        ).get_json()
        seen_selected_pods = []

        def fake_openshift_check(_service, config):
            seen_selected_pods.append(config.selected_pods)
            return CheckResult(
                status="success",
                pod_results=[
                    {
                        "name": name,
                        "type": "pod",
                        "version": "9.9.9",
                        "status": "success",
                        "message": "",
                    }
                    for name in config.selected_pods
                ],
            )

        with patch(
            "Backend.services.openshift_service.OpenShiftService.check",
            fake_openshift_check,
        ):
            response = self.client.post(
                "/api/checks/processes",
                json={"process_ids": [process["id"]]},
            )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(seen_selected_pods, [("orders-api-7f4c",)])
        results = response.get_json()[0]["results"][0]["pod_results"]
        self.assertEqual([pod["name"] for pod in results], ["orders-api-7f4c"])

    def test_history_excel_and_pdf_exports(self):
        seed_demo_data(self.app)
        history = self.client.get("/api/history").get_json()
        self.assertGreater(len(history), 0)
        pod_history = [
            item for item in history
            if item["system_name"] == "SystemB_1" and item.get("pod_name")
        ]
        self.assertTrue(pod_history)
        self.assertFalse([
            item for item in history
            if item["connection_type"] == "OPENSHIFT_PODS" and not item.get("pod_name")
        ])
        self.assertIn(
            "orders-api-7f4c",
            {item["pod_name"] for item in pod_history},
        )
        regular_history = [
            item for item in history
            if item["connection_type"] != "OPENSHIFT_PODS"
        ]
        self.assertTrue(regular_history)
        self.assertTrue(all(item.get("pod_name") is None for item in regular_history))

        excel = self.client.post(
            "/api/export/history/excel", json={"rows": history}
        )
        self.assertEqual(excel.status_code, 200)
        self.assertIn("spreadsheetml", excel.content_type)
        self.assertGreater(len(excel.data), 1000)
        workbook = load_workbook(BytesIO(excel.data), read_only=True)
        exported_headers = [
            cell.value for cell in next(workbook.active.iter_rows(max_row=1))
        ]
        self.assertEqual(exported_headers, HISTORY_HEADERS)
        rows = list(workbook.active.iter_rows(min_row=2, values_only=True))
        self.assertIn("orders-api-7f4c", {row[4] for row in rows})
        workbook.close()

        pdf = self.client.post(
            "/api/export/history/pdf", json={"rows": history}
        )
        self.assertEqual(pdf.status_code, 200)
        self.assertEqual(pdf.content_type, "application/pdf")
        self.assertGreater(len(pdf.data), 1000)

        csv_response = self.client.post(
            "/api/export/history/csv", json={"rows": history}
        )
        self.assertEqual(csv_response.status_code, 200)
        csv_text = csv_response.data.decode("utf-8-sig")
        self.assertIn("Pod Name", csv_text)
        self.assertIn("orders-api-7f4c", csv_text)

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
            self.assertEqual(run.status, "success")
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

    def test_dark_home_navigation_cards_have_explicit_readable_style(self):
        css_path = Path(__file__).resolve().parents[1] / "Frontend" / "static" / "css" / "atlas.css"
        css = css_path.read_text(encoding="utf-8")
        self.assertIn(".atlas-checkbox", css)
        self.assertIn(".version-parent-checkbox", css)
        self.assertIn(".version-pod-checkbox { width: 13px;", css)
        self.assertIn(
            ".pod-results-scroll { max-height: 306px; overflow: auto; }",
            css,
        )
        self.assertIn(
            ".pod-details-row > td { padding: 16px 44px 16px 18px;",
            css,
        )
        self.assertIn(
            ".process-controls-panel { margin-bottom: 18px;",
            css,
        )
        self.assertIn(".process-pod-options {", css)
        self.assertIn("max-height: 132px;", css)
        self.assertIn("overflow-y: auto;", css)
        self.assertIn(".comparison-selection-panel { margin-bottom: 18px;", css)
        self.assertIn(".admin-identity-badge", css)
        self.assertIn(".inline-alert.warning", css)
        self.assertIn('[data-theme="dark"] .home-card {', css)
        self.assertIn('[data-theme="dark"] .home-card small', css)
        self.assertIn('[data-theme="dark"] .home-card-icon', css)
        self.assertIn('[data-theme="light"] .hero {', css)
        self.assertIn('[data-theme="dark"] .theme-logo .unit-logo-dark', css)

    def test_admin_identity_badge_only_after_admin_login(self):
        anonymous = self.client.get("/").data.decode("utf-8")
        self.assertNotIn("admin-identity-badge", anonymous)
        self.login()
        admin_home = self.client.get("/").data.decode("utf-8")
        self.assertIn("admin-identity-badge", admin_home)
        self.assertIn("מנהל", admin_home)
        brand_link = admin_home.split('<a class="brand"', 1)[1].split("</a>", 1)[0]
        self.assertNotIn("admin-identity-badge", brand_link)

    def test_add_process_option_is_only_rendered_for_admin(self):
        anonymous = self.client.get("/processes").data.decode("utf-8")
        self.assertNotIn('id="add-process"', anonymous)
        self.login()
        admin_processes = self.client.get("/processes").data.decode("utf-8")
        self.assertIn('id="add-process"', admin_processes)

    def test_admin_login_updates_badge_state_in_frontend(self):
        javascript = frontend_javascript_source()
        self.assertIn("setAdminAuthenticated(true);", javascript)
        self.assertIn('$(".brand-identity").append(badge);', javascript)

    def test_exports_prioritize_selected_versions_and_processes(self):
        javascript = frontend_javascript_source()
        self.assertIn(
            "if (!hasSelection) return buildVersionExportRows(rows);",
            javascript,
        )
        self.assertIn("selectedSystemIds.has(system.id)", javascript)
        self.assertIn("selectedPods.has(pod.name)", javascript)
        self.assertIn(
            "processes.filter((process) => selectedProcessIds.has(process.id))",
            javascript,
        )
        self.assertIn(": filteredProcesses", javascript)

    def test_pdf_hebrew_is_converted_to_visual_rtl_order(self):
        self.assertEqual(ExportService._rtl_text("שם תהליך"), "ךילהת םש")

    def test_script_runner_extracts_last_valid_json_with_logs(self):
        stdout = (
            "starting check\n"
            '{"status":"success","system":"Old","version":"1.0"}\n'
            "more logs\n"
            '{"status":"success","system":"New","version":"2.0"}\n'
            "finished"
        )
        payload = ScriptRunnerService._extract_result(stdout)
        self.assertEqual(payload["system"], "New")
        self.assertEqual(payload["version"], "2.0")

    def test_admin_login_rate_limit_and_missing_configuration(self):
        for _attempt in range(4):
            self.assertEqual(
                self.client.post(
                    "/api/admin/login", json={"password": "wrong"}
                ).status_code,
                401,
            )
        self.assertEqual(
            self.client.post(
                "/api/admin/login", json={"password": "wrong"}
            ).status_code,
            429,
        )

        fresh_limiter = type(
            self.app.extensions["admin_login_limiter"]
        )()
        self.app.extensions["admin_login_limiter"] = fresh_limiter
        self.app.config["ADMIN_PASSWORD"] = ""
        response = self.client.post(
            "/api/admin/login", json={"password": "anything"}
        )
        self.assertEqual(response.status_code, 503)


if __name__ == "__main__":
    unittest.main()
