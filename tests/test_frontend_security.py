from __future__ import annotations

import json
import shutil
import subprocess
import unittest
from pathlib import Path


class FrontendSecurityTestCase(unittest.TestCase):
    @unittest.skipUnless(shutil.which("node"), "Node.js is required for this JavaScript test")
    def test_escape_html_escapes_markup_and_attribute_characters(self):
        source = (
            Path(__file__).resolve().parents[1]
            / "Frontend"
            / "static"
            / "js"
            / "formatters.js"
        ).read_text(encoding="utf-8")
        helper = source[
            source.index("export const escapeHtml =")
            : source.index("export const normalizeTimestamp =")
        ].replace("export const escapeHtml =", "const escapeHtml =", 1)
        values = [None, "<script>alert('x')</script>", '"quoted" & <tag>']
        script = (
            helper
            + f"process.stdout.write(JSON.stringify({json.dumps(values)}"
            + ".map(escapeHtml)));"
        )

        result = subprocess.run(
            ["node", "-e", script],
            check=True,
            capture_output=True,
            text=True,
            encoding="utf-8",
        )

        self.assertEqual(
            json.loads(result.stdout),
            [
                "",
                "&lt;script&gt;alert(&#039;x&#039;)&lt;/script&gt;",
                "&quot;quoted&quot; &amp; &lt;tag&gt;",
            ],
        )
