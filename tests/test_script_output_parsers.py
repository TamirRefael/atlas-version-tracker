from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from Backend.scripts._output_parsers import (
    parse_pod_payload,
    parse_system_a_output,
    parse_system_b_output,
    parse_system_c_output,
    parse_system_d1_output,
    parse_system_d2_output,
    parse_system_e_output,
    select_subsystem_versions,
)
from Backend.services.script_runner_service import ScriptRunnerService
from Backend.services.ssh_service import SSHService
from Backend.services.url_service import URLService
from Backend.services.version_cache_service import VersionCacheService
from Backend.services.version_parsing import extract_version


FIXTURES = Path(__file__).parent / "fixtures" / "sample_outputs"
PROJECT_ROOT = Path(__file__).resolve().parents[1]


def fixture(name: str) -> str:
    return (FIXTURES / name).read_text(encoding="utf-8")


class ScriptOutputParserTestCase(unittest.TestCase):
    def test_system_a_galaxy_sample(self):
        self.assertEqual(
            parse_system_a_output(fixture("system_a.txt")),
            ["23.46.7"],
        )

    def test_system_e_multi_result_sample_omits_failed_target_names(self):
        self.assertEqual(
            parse_system_e_output(fixture("system_e.txt")),
            ["17.3.0", "17.1.0", "20.18.0", "19.68.9"],
        )

    def test_system_c_uses_final_version_not_informational_version(self):
        self.assertEqual(
            parse_system_c_output(fixture("system_c.txt")),
            ["1.6.0"],
        )

    def test_system_d_samples_return_only_version_numbers(self):
        self.assertEqual(
            parse_system_d1_output(fixture("system_d_1.txt")),
            ["2.7.5"],
        )
        self.assertEqual(
            parse_system_d2_output(fixture("system_d_2.txt")),
            ["3.0.5"],
        )

    def test_system_b_table_supports_multiple_versions_without_pod_names(self):
        versions = parse_system_b_output(
            fixture("system_b_1_table.txt")
        )
        self.assertEqual(
            versions,
            ["2.1.2", "1.7.5", "1.6.3", "1.1.1", "3.2.1", "3.2.2"],
        )
        self.assertFalse(any("service" in version for version in versions))

    def test_system_b_package_json_and_pom_xml_fallback_formats(self):
        self.assertEqual(
            parse_pod_payload(fixture("system_b_1_package.json")),
            "2.1.2",
        )
        self.assertEqual(
            parse_pod_payload(fixture("system_b_1_pom.xml")),
            "1.7.5",
        )

    def test_system_b_can_select_versions_for_atlas_subsystem(self):
        records = [
            ("combat-data-writer-service-abc", "1.6.3"),
            ("connectivity-resolver-service-v3-def", "3.2.2"),
        ]
        self.assertEqual(
            select_subsystem_versions(
                records,
                "connectivity-resolver-service-v3",
            ),
            ["3.2.2"],
        )

    def test_runner_keeps_structured_versions_and_raw_output(self):
        with tempfile.TemporaryDirectory() as directory:
            scripts_dir = Path(directory)
            script = scripts_dir / "sample.py"
            script.write_text("# test placeholder\n", encoding="utf-8")
            stdout = json.dumps(
                {
                    "status": "success",
                    "system": "SystemB_1",
                    "version": "2.1.2 | 1.7.5",
                    "versions": ["2.1.2", "1.7.5"],
                    "raw_output": "pod-a | 2.1.2\npod-b | 1.7.5",
                }
            )
            completed = SimpleNamespace(
                stdout=stdout,
                stderr="",
                returncode=0,
            )
            system = SimpleNamespace(
                script_path="sample.py",
                to_dict=lambda: {"system_name": "SystemB_1"},
            )
            with patch(
                "Backend.services.script_runner_service.subprocess.run",
                return_value=completed,
            ):
                result = ScriptRunnerService(scripts_dir).check(system)

        self.assertEqual(result.version, "2.1.2 | 1.7.5")
        self.assertEqual(result.versions, ["2.1.2", "1.7.5"])
        self.assertIn("pod-a", result.raw_output)

    def test_cache_reconstructs_multi_version_list(self):
        system = SimpleNamespace(
            last_status="success",
            latest_version="2.1.2 | 1.7.5",
            connection_type="URL_VERSION",
            to_dict=lambda: {"id": 1},
        )
        result = VersionCacheService.stored_results([system])[0]
        self.assertEqual(result["version"], "2.1.2 | 1.7.5")
        self.assertEqual(result["versions"], ["2.1.2", "1.7.5"])

    def test_adapters_preserve_reference_connection_primitives(self):
        system_c = (
            PROJECT_ROOT / "Backend" / "scripts" / "SystemC.py"
        ).read_text(encoding="utf-8")
        system_d = (
            PROJECT_ROOT / "Backend" / "scripts" / "SystemD_1.py"
        ).read_text(encoding="utf-8")
        system_e = (
            PROJECT_ROOT / "Backend" / "scripts" / "System_E.py"
        ).read_text(encoding="utf-8")
        system_b = (
            PROJECT_ROOT / "Backend" / "scripts" / "SystemB_1.py"
        ).read_text(encoding="utf-8")

        for ssh_script in (system_c, system_d):
            self.assertIn("paramiko.AutoAddPolicy()", ssh_script)
            self.assertIn("timeout=10", ssh_script)
            self.assertNotIn("RejectPolicy", ssh_script)
        self.assertIn(
            "requests.get(url, timeout=10, verify=False)",
            system_e,
        )
        self.assertIn(
            '["sh", "-c", "cat /usr/src/app/package.json"]',
            system_b,
        )
        self.assertIn('["sh", "-c", "cat /pom.xml"]', system_b)


class PlainParserVersionExtractionTestCase(unittest.TestCase):
    """PLAIN parsing should return bare version numbers like the original scripts."""

    def test_extract_version_finds_bare_number(self):
        self.assertEqual(extract_version("ErezConnLayer-v2.7.5"), "2.7.5")
        self.assertEqual(extract_version("v3.0.5"), "3.0.5")
        self.assertIsNone(extract_version("no version here"))

    def test_ssh_plain_returns_version_not_whole_line(self):
        self.assertEqual(
            SSHService._parse("ErezConnLayer-v2.7.5", "PLAIN"),
            "2.7.5",
        )
        # Output without a version-like token falls back to the first line.
        self.assertEqual(
            SSHService._parse("build-alpha\nsecond line", "PLAIN"),
            "build-alpha",
        )

    def test_ssh_regex_parser_selects_specific_component(self):
        output = (
            "RakiaScripts-v2.2.3-RELEASE.x86_64\n"
            "RakiaControlVertx-v1.6.0-RELEASE.x86_64"
        )
        self.assertEqual(
            SSHService._parse(
                output,
                r"REGEX:RakiaControlVertx-v(\d+(?:\.\d+)+)",
            ),
            "1.6.0",
        )

    def test_url_plain_extracts_version_from_body(self):
        self.assertEqual(
            URLService._parse('build "atlas" version "17.3.0" here\nrest', "PLAIN"),
            "17.3.0",
        )


if __name__ == "__main__":
    unittest.main()
