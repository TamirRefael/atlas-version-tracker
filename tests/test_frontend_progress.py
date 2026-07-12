from __future__ import annotations

import json
import shutil
import subprocess
import unittest
from pathlib import Path

PROGRESS_URI = (
    Path(__file__).resolve().parents[1]
    / "Frontend"
    / "static"
    / "js"
    / "progress.js"
).as_uri()


@unittest.skipUnless(shutil.which("node"), "Node.js is required for this JavaScript test")
class PodProgressTestCase(unittest.TestCase):
    def run_node(self, script: str) -> dict:
        result = subprocess.run(
            ["node", "--input-type=module", "-e", script],
            check=True,
            capture_output=True,
            text=True,
            encoding="utf-8",
        )
        return json.loads(result.stdout)

    def test_pod_weighted_units_for_mixed_systems(self):
        script = f"""
import {{
  buildRunWeights, totalRunUnits, completedRunUnits, progressPercent
}} from {json.dumps(PROGRESS_URI)};
const weights = buildRunWeights([
  {{ id: 1, pod_count: 10 }},
  {{ id: 2, pod_count: 0 }},
  {{ id: 3 }},
]);
process.stdout.write(JSON.stringify({{
  weights,
  total: totalRunUnits(weights),
  afterPodSystem: completedRunUnits(weights, [1]),
  afterAll: completedRunUnits(weights, [1, 2, 3]),
  percentAfterPodSystem: progressPercent(
    completedRunUnits(weights, [1]), totalRunUnits(weights)
  ),
  percentAfterPlainSystem: progressPercent(
    completedRunUnits(weights, [2]), totalRunUnits(weights)
  ),
}}));
"""
        data = self.run_node(script)
        # A system with 10 pods weighs 10 units; systems without pods weigh 1.
        self.assertEqual(data["weights"], {"1": 10, "2": 1, "3": 1})
        self.assertEqual(data["total"], 12)
        self.assertEqual(data["afterPodSystem"], 10)
        self.assertEqual(data["afterAll"], 12)
        # Finishing the pod-heavy system moves the bar much more than the
        # plain system (83% vs 8%) instead of both counting as one equal unit.
        self.assertEqual(data["percentAfterPodSystem"], 83)
        self.assertEqual(data["percentAfterPlainSystem"], 8)

    def test_percent_is_clamped_and_never_moves_backwards(self):
        script = f"""
import {{ progressPercent }} from {json.dumps(PROGRESS_URI)};
process.stdout.write(JSON.stringify({{
  neverBackwards: progressPercent(0, 10, 40),
  neverOver100: progressPercent(25, 10, 0),
  zeroTotalKeepsPrevious: progressPercent(5, 0, 7),
  finishes: progressPercent(10, 10, 95),
}}));
"""
        data = self.run_node(script)
        self.assertEqual(data["neverBackwards"], 40)
        self.assertEqual(data["neverOver100"], 100)
        self.assertEqual(data["zeroTotalKeepsPrevious"], 7)
        self.assertEqual(data["finishes"], 100)

    def test_simulator_advances_gradually_and_stops_at_95_percent(self):
        script = f"""
import {{
  createPodProgressSimulator, progressPercent
}} from {json.dumps(PROGRESS_URI)};
let scheduled = null;
let setCalls = 0;
let clearCalls = 0;
const ticks = [];
const simulator = createPodProgressSimulator({{
  weight: 10,
  tickMs: 1000,
  estimatedMsPerPod: 1000,
  onTick: (units) => ticks.push(units),
  setIntervalFn: (fn) => {{ setCalls += 1; scheduled = fn; return setCalls; }},
  clearIntervalFn: () => {{ clearCalls += 1; scheduled = null; }},
}});
simulator.start();
for (let index = 0; index < 30 && scheduled; index += 1) scheduled();
process.stdout.write(JSON.stringify({{
  ticks,
  setCalls,
  clearCalls,
  stillRunning: simulator.isRunning(),
  maxPercent: progressPercent(Math.max(...ticks), 10),
}}));
"""
        data = self.run_node(script)
        # Gradual per-pod steps: ~10% after the first estimated pod, ~20%
        # after the second, and so on.
        self.assertEqual(data["ticks"][0], 1)
        self.assertEqual(data["ticks"][1], 2)
        self.assertEqual(data["ticks"][2], 3)
        # The simulation stops at 95% of the system's share and waits for the
        # server to confirm completion — it never fakes 100%.
        self.assertEqual(max(data["ticks"]), 9.5)
        self.assertEqual(data["maxPercent"], 95)
        # The timer cleaned itself up once the cap was reached.
        self.assertFalse(data["stillRunning"])
        self.assertEqual(data["setCalls"], 1)
        self.assertEqual(data["clearCalls"], 1)

    def test_simulator_timers_are_cleaned_up_without_duplicates(self):
        script = f"""
import {{ createPodProgressSimulator }} from {json.dumps(PROGRESS_URI)};
let active = 0;
let setCalls = 0;
let clearCalls = 0;
const simulator = createPodProgressSimulator({{
  weight: 5,
  onTick: () => null,
  setIntervalFn: () => {{ active += 1; setCalls += 1; return setCalls; }},
  clearIntervalFn: () => {{ active -= 1; clearCalls += 1; }},
}});
simulator.start();
simulator.start();
const activeAfterRestart = active;
simulator.stop();
simulator.stop();
const zeroWeight = createPodProgressSimulator({{
  weight: 0,
  onTick: () => null,
  setIntervalFn: () => {{ active += 1; return 99; }},
  clearIntervalFn: () => {{ active -= 1; }},
}});
zeroWeight.start();
process.stdout.write(JSON.stringify({{
  activeAfterRestart,
  active,
  setCalls,
  clearCalls,
  running: simulator.isRunning(),
  zeroWeightRunning: zeroWeight.isRunning(),
}}));
"""
        data = self.run_node(script)
        # Restarting replaces the previous timer instead of stacking a second
        # one, and stop is idempotent — no timer survives.
        self.assertEqual(data["activeAfterRestart"], 1)
        self.assertEqual(data["active"], 0)
        self.assertEqual(data["setCalls"], 2)
        self.assertEqual(data["clearCalls"], 2)
        self.assertFalse(data["running"])
        # Systems without pod weight never start a timer at all.
        self.assertFalse(data["zeroWeightRunning"])

    def test_completed_run_reaches_exactly_100_percent(self):
        script = f"""
import {{
  buildRunWeights, totalRunUnits, completedRunUnits, progressPercent
}} from {json.dumps(PROGRESS_URI)};
const weights = buildRunWeights([{{ id: 7, pod_count: 10 }}]);
const total = totalRunUnits(weights);
const simulatedBeforeFinish = progressPercent(9.5, total);
const done = progressPercent(
  completedRunUnits(weights, [7]), total, simulatedBeforeFinish
);
process.stdout.write(JSON.stringify({{ simulatedBeforeFinish, done }}));
"""
        data = self.run_node(script)
        # A lone pod system holds at 95% while its request is running, then
        # snaps to exactly 100% when the server confirms completion.
        self.assertEqual(data["simulatedBeforeFinish"], 95)
        self.assertEqual(data["done"], 100)


if __name__ == "__main__":
    unittest.main()
