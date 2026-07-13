import unittest
from unittest.mock import patch

from Backend.services.result import CheckResult
from tools.seed_demo_data import seed_demo_data

from tests.base import AtlasTestCase


class ProcessesTestCase(AtlasTestCase):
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


if __name__ == "__main__":
    unittest.main()
