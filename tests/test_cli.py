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

    def test_cli_probe_fails_when_tools_list_errors(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            srv = root / "srv.py"
            srv.write_text(
                """\
import json, sys
for line in sys.stdin:
    line = line.strip()
    if not line:
        continue
    msg = json.loads(line)
    if msg.get("method") == "initialize":
        print(json.dumps({
            "jsonrpc": "2.0",
            "id": msg["id"],
            "result": {"protocolVersion": "2024-11-05", "capabilities": {"tools": {}}, "serverInfo": {"name": "s", "version": "1"}},
        }), flush=True)
    elif msg.get("method") == "tools/list":
        print(json.dumps({"jsonrpc": "2.0", "id": msg["id"], "error": {"code": -32000, "message": "boom"}}), flush=True)
""",
                encoding="utf-8",
            )
            (root / ".mcp.json").write_text(
                json.dumps({"mcpServers": {"bad": {"command": sys.executable, "args": [str(srv)]}}}),
                encoding="utf-8",
            )
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = main(["check", str(root), "--no-binary-check", "--probe", "--json"])

            self.assertEqual(rc, 1)
            payload = json.loads(buf.getvalue())
            self.assertEqual(payload["summary"]["probes_failed"], 1)
            self.assertFalse(payload["probes"][0]["ok"])
            self.assertEqual(payload["probes"][0]["protocol_version"], "2024-11-05")


if __name__ == "__main__":
    unittest.main()
