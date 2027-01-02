"""Verify synthetic example MCP client configs stay clean/flagged as documented."""

import contextlib
import io
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from mcp_doctor.cli import main


class TestExamples(unittest.TestCase):
    def test_clean_example_exits_zero(self) -> None:
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = main(["check", str(ROOT / "examples" / "clean"), "--no-binary-check"])
        self.assertEqual(rc, 0)
        self.assertIn("No issues found.", buf.getvalue())

    def test_flagged_example_exits_one_and_redacts_token(self) -> None:
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = main(
                ["check", str(ROOT / "examples" / "flagged"), "--no-binary-check", "--strict", "--format", "markdown"]
            )
        out = buf.getvalue()
        self.assertEqual(rc, 1)
        self.assertIn("MCP004", out)
        self.assertNotIn("ghp_DemoPlaceholderToken1234567890", out)


if __name__ == "__main__":
    unittest.main()
