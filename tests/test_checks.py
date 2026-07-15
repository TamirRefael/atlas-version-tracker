import sys
import types
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

from Backend.services.openshift_service import OpenShiftService
from Backend.services.result import CheckResult
from tools.seed_demo_data import load_demo_pod_results, seed_demo_data

from tests.base import AtlasTestCase


class ChecksTestCase(AtlasTestCase):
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


    @patch.object(OpenShiftService, "check")
    def test_pod_scoped_check_of_healthy_pods_keeps_system_partial(
        self,
        openshift_check,
    ):
        # SystemB_1 ships with a previously-failed pod (orders-scheduler-91ab).
        # Re-checking only the healthy pods must not flip the overall system
        # status to "success" — it has to stay "partial".
        demo_pods = load_demo_pod_results()

        def fresh_pod_result(config):
            pods = demo_pods[config.system_name]
            selected = set(config.selected_pods or [])
            if selected:
                pods = [pod for pod in pods if pod["name"] in selected]
            return CheckResult(
                "success",
                pod_results=[dict(pod) for pod in pods],
                message="ok",
            )

        openshift_check.side_effect = fresh_pod_result
        seed_demo_data(self.app)
        self.login()
        systems = self.client.get("/api/systems").get_json()
        system_b1 = next(
            system for system in systems
            if system["system_name"] == "SystemB_1"
        )
        healthy = [
            pod["name"] for pod in system_b1["pod_results"]
            if pod["status"] == "success"
        ]
        failed = [
            pod["name"] for pod in system_b1["pod_results"]
            if pod["status"] == "failed"
        ]
        # The scenario needs both healthy and previously-failed pods present.
        self.assertTrue(healthy)
        self.assertTrue(failed)

        started = self.client.post(
            "/api/checks/runs",
            json={
                "system_ids": [system_b1["id"]],
                "pod_selections": {str(system_b1["id"]): healthy},
            },
        ).get_json()
        run_id = started["run_id"]
        response = self.client.post(
            f"/api/checks/runs/{run_id}/systems/{system_b1['id']}", json={}
        ).get_json()
        # The per-system result the versions page renders must be "partial".
        self.assertEqual(response["result"]["status"], "partial")

        reloaded = self.client.get("/api/systems").get_json()
        system_after = next(
            system for system in reloaded if system["id"] == system_b1["id"]
        )
        self.assertEqual(system_after["last_status"], "partial")

    @patch.object(OpenShiftService, "check")
    def test_pod_scoped_check_of_all_pods_success_marks_system_success(
        self,
        openshift_check,
    ):
        # When every pod passes, the system is "success" — the partial guard
        # must not permanently pin a healthy system to "partial".
        demo_pods = load_demo_pod_results()

        def all_success(config):
            pods = demo_pods[config.system_name]
            selected = set(config.selected_pods or [])
            if selected:
                pods = [pod for pod in pods if pod["name"] in selected]
            return CheckResult(
                "success",
                pod_results=[{**dict(pod), "status": "success", "version": "9.9.9"} for pod in pods],
                message="ok",
            )

        openshift_check.side_effect = all_success
        seed_demo_data(self.app)
        self.login()
        systems = self.client.get("/api/systems").get_json()
        system_b1 = next(
            system for system in systems
            if system["system_name"] == "SystemB_1"
        )
        all_names = [pod["name"] for pod in system_b1["pod_results"]]
        started = self.client.post(
            "/api/checks/runs",
            json={
                "system_ids": [system_b1["id"]],
                "pod_selections": {str(system_b1["id"]): all_names},
            },
        ).get_json()
        run_id = started["run_id"]
        response = self.client.post(
            f"/api/checks/runs/{run_id}/systems/{system_b1['id']}", json={}
        ).get_json()
        self.assertEqual(response["result"]["status"], "success")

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


if __name__ == "__main__":
    unittest.main()
