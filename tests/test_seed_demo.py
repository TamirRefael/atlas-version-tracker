import unittest
from pathlib import Path

from tools.seed_demo_data import load_demo_pod_results, seed_demo_data

from tests.base import AtlasTestCase


class SeedDemoTestCase(AtlasTestCase):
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


if __name__ == "__main__":
    unittest.main()
