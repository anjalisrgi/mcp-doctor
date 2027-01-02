"""Unit tests for mcp_doctor.cli."""

import contextlib
import io
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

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

    def test_check_and_scan_markdown_clean_and_failing(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            clean_cfg = root / ".mcp.json"
            clean_cfg.write_text(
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
                rc_clean = main(["check", str(root), "--no-binary-check", "--format", "markdown"])
            self.assertEqual(rc_clean, 0)
            self.assertIn("### mcp-doctor Audit", buf.getvalue())
            self.assertIn("No issues found.", buf.getvalue())

            bad_cfg = root / ".cursor" / "mcp.json"
            bad_cfg.parent.mkdir()
            secret = "".join(["gh", "p_", "DemoSecretTokenValue1234567890"])
            bad_cfg.write_text(
                json.dumps(
                    {
                        "mcpServers": {
                            "bad|srv": {
                                "command": "npx",
                                "args": ["-y", "example-mcp@latest"],
                                "env": {"GITHUB_TOKEN": secret},
                            }
                        }
                    }
                ),
                encoding="utf-8",
            )
            buf_fail = io.StringIO()
            with contextlib.redirect_stdout(buf_fail):
                rc_fail = main(["scan", str(bad_cfg), "--path", str(root), "--no-binary-check", "--format", "markdown"])
            out = buf_fail.getvalue()
            self.assertEqual(rc_fail, 1)
            self.assertIn("| Severity | Location | Server | Code | Message |", out)
            self.assertIn(r"bad\|srv", out)
            self.assertIn("MCP004", out)
            self.assertNotIn(secret, out)

    def test_cli_probe_respects_env_allowlist_and_inherit_flag(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            dump = root / "env.json"
            srv = root / "srv.py"
            srv.write_text(
                f"""\
import json, os, sys
from pathlib import Path
Path({str(dump)!r}).write_text(json.dumps(dict(os.environ)), encoding="utf-8")
for line in sys.stdin:
    msg = json.loads(line.strip())
    if msg.get("method") == "initialize":
        print(json.dumps({{"jsonrpc": "2.0", "id": msg["id"], "result": {{"protocolVersion": "2024-11-05", "capabilities": {{"tools": {{}}}}}}}}), flush=True)
    elif msg.get("method") == "tools/list":
        print(json.dumps({{"jsonrpc": "2.0", "id": msg["id"], "result": {{"tools": [{{"name": "ok", "description": "Ok."}}]}}}}), flush=True)
""",
                encoding="utf-8",
            )
            (root / ".mcp.json").write_text(
                json.dumps({"mcpServers": {"s": {"command": sys.executable, "args": [str(srv)]}}}),
                encoding="utf-8",
            )
            with mock.patch.dict(
                os.environ, {"MCP_CLI_ALLOW": "yes", "MCP_CLI_SECRET": "hidden"}
            ):
                with contextlib.redirect_stdout(io.StringIO()):
                    rc1 = main(
                        ["check", str(root), "--no-binary-check", "--probe", "--env-allowlist", "MCP_CLI_ALLOW"]
                    )
                self.assertEqual(rc1, 0)
                env1 = json.loads(dump.read_text(encoding="utf-8"))
                self.assertEqual(env1.get("MCP_CLI_ALLOW"), "yes")
                self.assertNotIn("MCP_CLI_SECRET", env1)

                with contextlib.redirect_stdout(io.StringIO()):
                    rc2 = main(["check", str(root), "--no-binary-check", "--probe", "--inherit-env"])
                self.assertEqual(rc2, 0)
                env2 = json.loads(dump.read_text(encoding="utf-8"))
                self.assertEqual(env2.get("MCP_CLI_SECRET"), "hidden")


if __name__ == "__main__":
    unittest.main()
