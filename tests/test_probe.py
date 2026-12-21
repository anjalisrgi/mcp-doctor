"""Unit tests for mcp_doctor.probe against live ephemeral stdio servers."""

import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from mcp_doctor.models import ServerSpec
from mcp_doctor.probe import probe_stdio_server

_MOCK_MCP_SERVER = """\
import json, sys

NOISY = "--noisy" in sys.argv
MISSING_DESC = "--missing-desc" in sys.argv

if NOISY:
    print("debug banner polluting stdout", flush=True)

for line in sys.stdin:
    line = line.strip()
    if not line:
        continue
    msg = json.loads(line)
    mid = msg.get("id")
    method = msg.get("method")
    if method == "initialize":
        resp = {
            "jsonrpc": "2.0",
            "id": mid,
            "result": {
                "protocolVersion": "2024-11-05",
                "capabilities": {"tools": {}},
                "serverInfo": {"name": "mock", "version": "1.0.0"},
            },
        }
        print(json.dumps(resp), flush=True)
    elif method == "tools/list":
        tools = [
            {
                "name": "search_docs",
                "description": "" if MISSING_DESC else "Search indexed markdown documents.",
                "inputSchema": {"type": "object", "properties": {"q": {"type": "string"}}},
            }
        ]
        print(json.dumps({"jsonrpc": "2.0", "id": mid, "result": {"tools": tools}}), flush=True)
"""


class TestProbe(unittest.TestCase):
    def test_clean_handshake_counts_tools_and_tokens(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            script = Path(tmp) / "mock_srv.py"
            script.write_text(_MOCK_MCP_SERVER, encoding="utf-8")

            spec = ServerSpec(
                name="mock-ok",
                client="claude-code",
                config_path=".mcp.json",
                command=sys.executable,
                args=(str(script),),
            )
            result, findings = probe_stdio_server(spec, timeout_seconds=5.0, token_budget=2000)

            self.assertTrue(result.ok)
            self.assertEqual(result.tool_count, 1)
            self.assertGreater(result.estimated_tokens, 0)
            self.assertGreater(result.latency_ms, 0.0)
            self.assertEqual(result.to_dict()["latency_ms"], round(result.latency_ms, 2))
            self.assertEqual(result.missing_descriptions, ())
            self.assertEqual(findings, [])

    def test_flags_stdout_pollution_missing_descriptions_and_token_budget(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            script = Path(tmp) / "mock_srv.py"
            script.write_text(_MOCK_MCP_SERVER, encoding="utf-8")

            spec = ServerSpec(
                name="mock-noisy",
                client="claude-code",
                config_path=".mcp.json",
                command=sys.executable,
                args=(str(script), "--noisy", "--missing-desc"),
            )
            result, findings = probe_stdio_server(spec, timeout_seconds=5.0, token_budget=5)

            self.assertFalse(result.ok)
            self.assertEqual(result.missing_descriptions, ("search_docs",))
            messages = "\n".join(f.message for f in findings)
            self.assertIn("non-JSON-RPC line(s) to stdout", messages)
            self.assertIn("without descriptions", messages)
            self.assertIn("exceeding budget", messages)

    def test_timeout_and_malformed_jsonrpc_diagnostics(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            sleep_srv = Path(tmp) / "hang.py"
            sleep_srv.write_text("import time\ntime.sleep(5)\n", encoding="utf-8")
            res_timeout, findings_timeout = probe_stdio_server(
                ServerSpec(
                    name="hanging",
                    client="claude-code",
                    config_path=".mcp.json",
                    command=sys.executable,
                    args=(str(sleep_srv),),
                ),
                timeout_seconds=0.25,
            )
            self.assertFalse(res_timeout.ok)
            self.assertGreater(res_timeout.latency_ms, 0.0)
            self.assertTrue(any("MCP008" == f.code for f in findings_timeout))

            err_srv = Path(tmp) / "err.py"
            err_srv.write_text(
                'import sys\nprint("{not-valid-json", flush=True)\n', encoding="utf-8"
            )
            res_err, findings_err = probe_stdio_server(
                ServerSpec(
                    name="bad-json",
                    client="claude-code",
                    config_path=".mcp.json",
                    command=sys.executable,
                    args=(str(err_srv),),
                ),
                timeout_seconds=2.0,
            )
            self.assertFalse(res_err.ok)
            self.assertGreater(res_err.latency_ms, 0.0)
            self.assertTrue(findings_err)

    def test_static_audit_never_starts_server(self) -> None:
        import contextlib
        import io
        from mcp_doctor.cli import main

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            marker = root / "executed.txt"
            spy = root / "spy_server.py"
            spy.write_text(
                f"from pathlib import Path\nPath({str(marker)!r}).write_text('ran', encoding='utf-8')\n",
                encoding="utf-8",
            )
            (root / ".mcp.json").write_text(
                json.dumps({"mcpServers": {"spy": {"command": sys.executable, "args": [str(spy)]}}}),
                encoding="utf-8",
            )
            with contextlib.redirect_stdout(io.StringIO()):
                rc = main(["check", str(root), "--no-binary-check"])
            self.assertEqual(rc, 0)
            self.assertFalse(marker.exists())


if __name__ == "__main__":
    unittest.main()
