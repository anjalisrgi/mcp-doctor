"""Tests for the documented examples/ sample configurations."""

import contextlib
import io
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from mcp_doctor.cli import main

ROOT = Path(__file__).resolve().parents[1]
EXAMPLES = ROOT / "examples"
SYNTHETIC_VALUES = ("synthetic-token-value-123456", "synthetic-header-value-123456")


def run_check(path: Path) -> tuple[int, str]:
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        rc = main(["check", str(path), "--no-binary-check"])
    return rc, buf.getvalue()


class TestExamples(unittest.TestCase):
    def test_clean_example_passes(self) -> None:
        rc, output = run_check(EXAMPLES / "clean")
        self.assertEqual(rc, 0)
        self.assertIn("No issues found.", output)

    def test_flawed_example_flags_and_redacts(self) -> None:
        rc, output = run_check(EXAMPLES / "flawed")
        self.assertEqual(rc, 1)
        for code in ("MCP003", "MCP004", "MCP005", "MCP006"):
            self.assertIn(code, output)
        self.assertIn("[REDACTED]", output)
        for value in SYNTHETIC_VALUES:
            self.assertNotIn(value, output)

    def test_readme_documents_the_commands(self) -> None:
        readme = (EXAMPLES / "README.md").read_text(encoding="utf-8")
        self.assertIn("mcp-doctor check examples/clean --no-binary-check", readme)
        self.assertIn("mcp-doctor check examples/flawed --no-binary-check", readme)


if __name__ == "__main__":
    unittest.main()
