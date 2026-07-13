import unittest
from io import BytesIO

from openpyxl import load_workbook

from Backend.services.export_service import ExportService, HISTORY_HEADERS, VERSION_HEADERS
from tools.seed_demo_data import seed_demo_data

from tests.base import AtlasTestCase


class ExportsTestCase(AtlasTestCase):
    def test_export_dates_are_displayed_in_israel_timezone(self):
        self.assertEqual(
            ExportService._format_date("2026-06-30T12:09:00Z"),
            "30/06/2026 15:09",
        )
        self.assertEqual(
            ExportService._format_date("2026-06-30T12:09:00"),
            "30/06/2026 15:09",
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


    def test_pdf_hebrew_is_converted_to_visual_rtl_order(self):
        self.assertEqual(ExportService._rtl_text("שם תהליך"), "ךילהת םש")


if __name__ == "__main__":
    unittest.main()
