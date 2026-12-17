"""Unit tests for mcp_doctor.cli."""

import contextlib
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from mcp_doctor.cli import main


class TestCLI(unittest.TestCase):
    def test_check_clean_repo_returns_zero(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / ".mcp.json").write_text(
                json.dumps(
                    {
                        "mcpServers": {
                            "local": {
                                "command": "python",
                                "args": ["-m", "demo"],
                                "env": {"API_KEY": "${API_KEY}"},
                            }
                        }
                    }
                ),
                encoding="utf-8",
            )

            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = main(["check", str(root), "--json"])

            self.assertEqual(rc, 0)
            payload = json.loads(buf.getvalue())
            self.assertEqual(payload["servers_count"], 1)
            self.assertEqual(payload["summary"]["errors"], 0)
            self.assertEqual(payload["summary"]["warnings"], 0)

    def test_scan_github_annotations_and_strict_exit_code(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            cfg = root / ".cursor" / "mcp.json"
            cfg.parent.mkdir()
            cfg.write_text(
                json.dumps(
                    {
                        "mcpServers": {
                            "pkg": {
                                "command": "npx",
                                "args": ["-y", "example-mcp@latest"],
                            }
                        }
                    }
                ),
                encoding="utf-8",
            )

            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc_normal = main(["scan", str(cfg), "--path", str(root), "--no-binary-check", "--format", "github"])
                rc_strict = main(
                    ["scan", str(cfg), "--path", str(root), "--no-binary-check", "--strict", "--format", "github"]
                )

            self.assertEqual(rc_normal, 0)
            self.assertEqual(rc_strict, 1)
            self.assertIn("::warning file=.cursor/mcp.json", buf.getvalue())
            self.assertIn("[MCP004]", buf.getvalue())


if __name__ == "__main__":
    unittest.main()
