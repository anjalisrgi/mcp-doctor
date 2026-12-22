"""Unit tests for mcp_doctor.probe against live ephemeral stdio servers."""

import contextlib
import ctypes
import io
import json
import os
from pathlib import Path
import sys
import tempfile
import time
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from mcp_doctor.cli import main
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


def _is_pid_running(pid: int) -> bool:
    if pid <= 0:
        return False
    if os.name == "nt":
        PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
        STILL_ACTIVE = 259
        kernel32 = ctypes.windll.kernel32
        handle = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
        if not handle:
            return False
        try:
            exit_code = ctypes.c_ulong()
            if kernel32.GetExitCodeProcess(handle, ctypes.byref(exit_code)):
                return exit_code.value == STILL_ACTIVE
            return False
        finally:
            kernel32.CloseHandle(handle)
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def _spec(script: Path, *args: str, name: str = "mock") -> ServerSpec:
    return ServerSpec(
        name=name,
        client="claude-code",
        config_path=".mcp.json",
        command=sys.executable,
        args=(str(script), *args),
    )


class TestProbe(unittest.TestCase):
    def test_clean_handshake_counts_tools_and_tokens(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            script = Path(tmp) / "mock_srv.py"
            script.write_text(_MOCK_MCP_SERVER, encoding="utf-8")

            result, findings = probe_stdio_server(
                _spec(script, name="mock-ok"), timeout_seconds=5.0, token_budget=2000
            )

            self.assertTrue(result.ok)
            self.assertEqual(result.protocol_version, "2024-11-05")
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

            result, findings = probe_stdio_server(
                _spec(script, "--noisy", "--missing-desc", name="mock-noisy"),
                timeout_seconds=5.0,
                token_budget=5,
            )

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
                _spec(sleep_srv, name="hanging"),
                timeout_seconds=0.25,
            )
            self.assertFalse(res_timeout.ok)
            self.assertGreater(res_timeout.latency_ms, 0.0)
            self.assertTrue(any(f.code == "MCP008" for f in findings_timeout))

            err_srv = Path(tmp) / "err.py"
            err_srv.write_text(
                'import sys\nprint("{not-valid-json", flush=True)\n', encoding="utf-8"
            )
            res_err, findings_err = probe_stdio_server(
                _spec(err_srv, name="bad-json"),
                timeout_seconds=2.0,
            )
            self.assertFalse(res_err.ok)
            self.assertGreater(res_err.latency_ms, 0.0)
            self.assertTrue(findings_err)

    def test_initialize_error_stops_further_requests(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            log_path = Path(tmp) / "methods.log"
            srv = Path(tmp) / "init_fail.py"
            srv.write_text(
                f"""\
import json, sys
from pathlib import Path
log = Path({str(log_path)!r})
for line in sys.stdin:
    line = line.strip()
    if not line:
        continue
    msg = json.loads(line)
    with log.open("a", encoding="utf-8") as fh:
        fh.write(msg.get("method", "") + "\\n")
    if msg.get("method") == "initialize":
        print(json.dumps({{"jsonrpc": "2.0", "id": msg["id"], "error": {{"code": -32602, "message": "bad init"}}}}), flush=True)
""",
                encoding="utf-8",
            )
            result, findings = probe_stdio_server(_spec(srv, name="init-fail"), timeout_seconds=2.0)

            self.assertFalse(result.ok)
            self.assertIn("bad init", result.error or "")
            self.assertTrue(any(f.code == "MCP008" and f.severity == "error" for f in findings))
            recorded = log_path.read_text(encoding="utf-8").splitlines()
            self.assertEqual(recorded, ["initialize"])

    def test_initialized_sent_only_after_successful_initialize(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            seq_path = Path(tmp) / "sequence.log"
            srv = Path(tmp) / "strict_seq.py"
            srv.write_text(
                f"""\
import json, sys
from pathlib import Path
seq = Path({str(seq_path)!r})
initialized_ack = False
init_replied = False
for line in sys.stdin:
    line = line.strip()
    if not line:
        continue
    msg = json.loads(line)
    method = msg.get("method")
    with seq.open("a", encoding="utf-8") as fh:
        fh.write(f"recv:{{method}}\\n")
    if method == "initialize":
        print(json.dumps({{
            "jsonrpc": "2.0",
            "id": msg["id"],
            "result": {{"protocolVersion": "2025-11-25", "capabilities": {{"tools": {{}}}}, "serverInfo": {{"name": "strict", "version": "1.0"}}}}
        }}), flush=True)
        with seq.open("a", encoding="utf-8") as fh:
            fh.write("sent:initialize_result\\n")
        init_replied = True
    elif method == "notifications/initialized":
        if not init_replied:
            sys.exit(2)
        initialized_ack = True
    elif method == "tools/list":
        if not initialized_ack:
            print(json.dumps({{"jsonrpc": "2.0", "id": msg["id"], "error": {{"code": -32002, "message": "not initialized"}}}}), flush=True)
        else:
            print(json.dumps({{"jsonrpc": "2.0", "id": msg["id"], "result": {{"tools": [{{"name": "ping", "description": "Ping endpoint."}}]}}}}), flush=True)
""",
                encoding="utf-8",
            )
            result, findings = probe_stdio_server(_spec(srv, name="strict-seq"), timeout_seconds=3.0)

            self.assertTrue(result.ok)
            self.assertEqual(result.protocol_version, "2025-11-25")
            self.assertEqual(result.tool_count, 1)
            self.assertEqual(findings, [])
            events = seq_path.read_text(encoding="utf-8").splitlines()
            self.assertEqual(
                events,
                [
                    "recv:initialize",
                    "sent:initialize_result",
                    "recv:notifications/initialized",
                    "recv:tools/list",
                ],
            )

    def test_missing_tools_list_response_fails_probe(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            srv = Path(tmp) / "missing_tools.py"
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
            "result": {"protocolVersion": "2024-11-05", "capabilities": {"tools": {}}, "serverInfo": {"name": "drop", "version": "1.0"}},
        }), flush=True)
    elif msg.get("method") == "tools/list":
        sys.exit(0)
""",
                encoding="utf-8",
            )
            result, findings = probe_stdio_server(_spec(srv, name="missing-tools"), timeout_seconds=2.0)

            self.assertFalse(result.ok)
            self.assertIn("Missing tools/list", result.error or "")
            self.assertTrue(any(f.code == "MCP008" and f.severity == "error" for f in findings))

    def test_tools_list_jsonrpc_error_fails_probe(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            srv = Path(tmp) / "tools_err.py"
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
            "result": {"protocolVersion": "2024-11-05", "capabilities": {"tools": {}}, "serverInfo": {"name": "err", "version": "1.0"}},
        }), flush=True)
    elif msg.get("method") == "tools/list":
        print(json.dumps({"jsonrpc": "2.0", "id": msg["id"], "error": {"code": -32601, "message": "Method not found"}}), flush=True)
""",
                encoding="utf-8",
            )
            result, findings = probe_stdio_server(_spec(srv, name="tools-err"), timeout_seconds=2.0)

            self.assertFalse(result.ok)
            self.assertIn("Method not found", result.error or "")
            self.assertTrue(any(f.code == "MCP008" and f.severity == "error" for f in findings))

    def test_valid_empty_tools_list_succeeds(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            srv = Path(tmp) / "empty_tools.py"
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
            "result": {"protocolVersion": "2024-11-05", "capabilities": {"tools": {}}, "serverInfo": {"name": "empty", "version": "1.0"}},
        }), flush=True)
    elif msg.get("method") == "tools/list":
        print(json.dumps({"jsonrpc": "2.0", "id": msg["id"], "result": {"tools": []}}), flush=True)
""",
                encoding="utf-8",
            )
            result, findings = probe_stdio_server(_spec(srv, name="empty-tools"), timeout_seconds=2.0)

            self.assertTrue(result.ok)
            self.assertEqual(result.tool_count, 0)
            self.assertIsNone(result.error)
            self.assertEqual(findings, [])

    def test_unsupported_protocol_version_is_reported(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            srv = Path(tmp) / "bad_proto.py"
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
            "result": {"protocolVersion": "1999-01-01", "capabilities": {"tools": {}}, "serverInfo": {"name": "legacy", "version": "0.1"}},
        }), flush=True)
""",
                encoding="utf-8",
            )
            result, findings = probe_stdio_server(_spec(srv, name="bad-proto"), timeout_seconds=2.0)

            self.assertFalse(result.ok)
            self.assertEqual(result.protocol_version, "1999-01-01")
            self.assertIn("protocolVersion", result.error or "")
            self.assertTrue(any("1999-01-01" in f.message for f in findings))

    def test_tools_list_pagination_is_handled(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            srv = Path(tmp) / "paged_tools.py"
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
            "result": {"protocolVersion": "2025-06-18", "capabilities": {"tools": {}}, "serverInfo": {"name": "paged", "version": "1.0"}},
        }), flush=True)
    elif msg.get("method") == "tools/list":
        cursor = (msg.get("params") or {}).get("cursor")
        if cursor is None:
            res = {"tools": [{"name": "tool_a", "description": "First paged tool."}], "nextCursor": "page-2"}
        elif cursor == "page-2":
            res = {"tools": [{"name": "tool_b", "description": "Second paged tool."}, {"name": "tool_c", "description": "Third paged tool."}]}
        else:
            res = {"tools": []}
        print(json.dumps({"jsonrpc": "2.0", "id": msg["id"], "result": res}), flush=True)
""",
                encoding="utf-8",
            )
            result, findings = probe_stdio_server(_spec(srv, name="paged-tools"), timeout_seconds=3.0)

            self.assertTrue(result.ok)
            self.assertEqual(result.protocol_version, "2025-06-18")
            self.assertEqual(result.tool_count, 3)
            self.assertEqual(findings, [])

    def test_probe_timeout_cleans_up_child_process(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            pid_file = Path(tmp) / "child.pid"
            srv = Path(tmp) / "sleep_forever.py"
            srv.write_text(
                f"""\
import os, time
with open({str(pid_file)!r}, "w", encoding="utf-8") as fh:
    fh.write(str(os.getpid()))
time.sleep(30)
""",
                encoding="utf-8",
            )
            result, findings = probe_stdio_server(_spec(srv, name="zombie-check"), timeout_seconds=0.8)

            self.assertFalse(result.ok)
            self.assertTrue(any(f.code == "MCP008" for f in findings))
            self.assertTrue(pid_file.exists(), "child server did not record its PID before timeout")
            child_pid = int(pid_file.read_text(encoding="utf-8").strip())
            for _ in range(15):
                if not _is_pid_running(child_pid):
                    break
                time.sleep(0.05)
            self.assertFalse(_is_pid_running(child_pid))

    def test_static_audit_never_executes_configured_command(self) -> None:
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
