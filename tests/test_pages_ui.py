from pathlib import Path

import unittest

from PIL import Image

from tests.base import AtlasTestCase


class PagesUiTestCase(AtlasTestCase):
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
        versions_check_button = (
            'id="run-checks" class="button primary large"'
        )
        processes_check_button = (
            'id="run-selected-processes" class="button primary large"'
        )
        self.assertIn(versions_check_button, versions_html)
        self.assertIn(processes_check_button, processes_html)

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


if __name__ == "__main__":
    unittest.main()
