from __future__ import annotations

import json
import shutil
import subprocess
import unittest
from pathlib import Path

FORMATTERS_URI = (
    Path(__file__).resolve().parents[1]
    / "Frontend"
    / "static"
    / "js"
    / "formatters.js"
).as_uri()


@unittest.skipUnless(shutil.which("node"), "Node.js is required for this JavaScript test")
class PodMergeTestCase(unittest.TestCase):
    def run_node(self, script: str) -> dict:
        result = subprocess.run(
            ["node", "--input-type=module", "-e", script],
            check=True,
            capture_output=True,
            text=True,
            encoding="utf-8",
        )
        return json.loads(result.stdout)

    def test_partial_check_of_2_pods_keeps_all_30_pods(self):
        script = f"""
import {{ mergePodResults }} from {json.dumps(FORMATTERS_URI)};
const existing = Array.from({{ length: 30 }}, (_, index) => ({{
  name: `pod-${{index}}`, version: "1.0.0", status: "success", message: ""
}}));
const checked = [
  {{ name: "pod-3", version: "2.0.0", status: "success", message: "" }},
  {{ name: "pod-7", version: "1.0.0", status: "failed", message: "timeout" }},
];
const merged = mergePodResults(existing, checked);
process.stdout.write(JSON.stringify({{
  total: merged.length,
  order: merged.map((pod) => pod.name),
  pod3: merged.find((pod) => pod.name === "pod-3"),
  pod7: merged.find((pod) => pod.name === "pod-7"),
  untouched: merged.filter((pod) =>
    pod.version === "1.0.0" && pod.status === "success"
  ).length,
}}));
"""
        data = self.run_node(script)
        # The counter must stay 30 — unchecked pods are not dropped.
        self.assertEqual(data["total"], 30)
        self.assertEqual(data["order"], [f"pod-{i}" for i in range(30)])
        # Only the two checked pods received new results.
        self.assertEqual(data["pod3"]["version"], "2.0.0")
        self.assertEqual(data["pod7"]["status"], "failed")
        self.assertEqual(data["pod7"]["message"], "timeout")
        self.assertEqual(data["untouched"], 28)

    def test_edge_cases(self):
        script = f"""
import {{ mergePodResults }} from {json.dumps(FORMATTERS_URI)};
const existing = [
  {{ name: "pod-a", version: "1" }},
  {{ name: "pod-b", version: "1" }},
];
process.stdout.write(JSON.stringify({{
  emptyExisting: mergePodResults([], [{{ name: "pod-x", version: "9" }}]).length,
  missingExisting: mergePodResults(undefined, [{{ name: "pod-x" }}]).length,
  emptyIncoming: mergePodResults(existing, []).length,
  newPodAppended: mergePodResults(existing, [{{ name: "pod-new", version: "9" }}])
    .map((pod) => pod.name),
}}));
"""
        data = self.run_node(script)
        # No prior pod list — the response is the whole truth.
        self.assertEqual(data["emptyExisting"], 1)
        self.assertEqual(data["missingExisting"], 1)
        # An empty response must not erase the existing list.
        self.assertEqual(data["emptyIncoming"], 2)
        # A pod that appeared for the first time is appended, not lost.
        self.assertEqual(data["newPodAppended"], ["pod-a", "pod-b", "pod-new"])


if __name__ == "__main__":
    unittest.main()
