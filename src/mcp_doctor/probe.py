"""Live stdio JSON-RPC handshake and tool-schema token budget probe for MCP servers."""

from __future__ import annotations

import json
import os
import subprocess
import time
from typing import Any

from mcp_doctor.models import Finding, ProbeResult, ServerSpec

_INIT_REQUEST = {
    "jsonrpc": "2.0",
    "id": 1,
    "method": "initialize",
    "params": {
        "protocolVersion": "2024-11-05",
        "capabilities": {},
        "clientInfo": {"name": "mcp-doctor", "version": "0.1.0"},
    },
}
_INITIALIZED_NOTIFICATION = {"jsonrpc": "2.0", "method": "notifications/initialized"}
_TOOLS_LIST_REQUEST = {"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}}


def estimate_tokens(payload: Any) -> int:
    """Estimate LLM prompt token overhead (~4 characters per token) for a JSON payload."""
    serialized = json.dumps(payload, separators=(",", ":"), ensure_ascii=False)
    return max(1, (len(serialized) + 3) // 4) if payload else 0


def probe_stdio_server(
    server: ServerSpec,
    *,
    timeout_seconds: float = 5.0,
    token_budget: int = 4000,
) -> tuple[ProbeResult, list[Finding]]:
    """Run an opt-in stdio MCP initialize + tools/list probe against `server`."""
    if not server.command:
        return (
            ProbeResult(
                server=server.name,
                ok=False,
                error="Live probe currently supports stdio servers with a 'command'.",
            ),
            [],
        )

    cmd = [server.command, *server.args]
    env = {**os.environ, **server.env}
    payload = (
        json.dumps(_INIT_REQUEST)
        + "\n"
        + json.dumps(_INITIALIZED_NOTIFICATION)
        + "\n"
        + json.dumps(_TOOLS_LIST_REQUEST)
        + "\n"
    )

    t0 = time.perf_counter()
    try:
        proc = subprocess.run(
            cmd,
            input=payload,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            env=env,
            timeout=timeout_seconds,
        )
    except subprocess.TimeoutExpired as exc:
        elapsed_ms = (time.perf_counter() - t0) * 1000
        return (
            ProbeResult(
                server=server.name,
                ok=False,
                latency_ms=elapsed_ms,
                error=f"Timed out after {timeout_seconds:.1f}s waiting for MCP JSON-RPC responses.",
            ),
            [
                Finding(
                    code="MCP008",
                    severity="error",
                    message=f"Server '{server.name}' timed out during live probe ({exc.timeout}s).",
                    file=server.config_path,
                    line=server.line,
                    server=server.name,
                )
            ],
        )
    except OSError as exc:
        elapsed_ms = (time.perf_counter() - t0) * 1000
        return (
            ProbeResult(
                server=server.name,
                ok=False,
                latency_ms=elapsed_ms,
                error=f"Failed to launch server: {exc}",
            ),
            [
                Finding(
                    code="MCP008",
                    severity="error",
                    message=f"Server '{server.name}' failed to start for probe: {exc}",
                    file=server.config_path,
                    line=server.line,
                    server=server.name,
                )
            ],
        )

    findings: list[Finding] = []
    responses: dict[int, dict[str, Any]] = {}
    noisy_stdout = 0

    for line in proc.stdout.splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        try:
            msg = json.loads(stripped)
        except json.JSONDecodeError:
            noisy_stdout += 1
            continue
        if isinstance(msg, dict) and isinstance(msg.get("id"), int):
            responses[msg["id"]] = msg

    stderr_lines = len([line for line in proc.stderr.splitlines() if line.strip()])
    if noisy_stdout:
        findings.append(
            Finding(
                code="MCP008",
                severity="error",
                message=(
                    f"Server '{server.name}' wrote {noisy_stdout} non-JSON-RPC line(s) to stdout; "
                    "stdio MCP servers must write logs to stderr only."
                ),
                file=server.config_path,
                line=server.line,
                server=server.name,
            )
        )

    init_resp = responses.get(1)
    if init_resp is None or "error" in init_resp or "result" not in init_resp:
        err_detail = (
            init_resp.get("error", {}).get("message")
            if isinstance(init_resp, dict) and isinstance(init_resp.get("error"), dict)
            else f"process exited with code {proc.returncode}"
        )
        findings.append(
            Finding(
                code="MCP008",
                severity="error",
                message=f"Server '{server.name}' failed MCP initialize handshake ({err_detail}).",
                file=server.config_path,
                line=server.line,
                server=server.name,
            )
        )
        return (
            ProbeResult(
                server=server.name,
                ok=False,
                stderr_lines=stderr_lines,
                latency_ms=(time.perf_counter() - t0) * 1000,
                error=f"Initialize failed: {err_detail}",
            ),
            findings,
        )

    tools_resp = responses.get(2)
    tools = []
    if isinstance(tools_resp, dict) and isinstance(tools_resp.get("result"), dict):
        raw_tools = tools_resp["result"].get("tools", [])
        if isinstance(raw_tools, list):
            tools = [t for t in raw_tools if isinstance(t, dict)]

    missing_desc = tuple(
        str(t.get("name", "<unnamed>"))
        for t in tools
        if not isinstance(t.get("description"), str) or not t["description"].strip()
    )
    est_tokens = estimate_tokens(tools)

    if missing_desc:
        findings.append(
            Finding(
                code="MCP008",
                severity="warning",
                message=(
                    f"Server '{server.name}' exposes {len(missing_desc)} tool(s) without "
                    f"descriptions: {', '.join(missing_desc)}."
                ),
                file=server.config_path,
                line=server.line,
                server=server.name,
            )
        )

    if token_budget > 0 and est_tokens > token_budget:
        findings.append(
            Finding(
                code="MCP008",
                severity="warning",
                message=(
                    f"Server '{server.name}' exposes {len(tools)} tools (~{est_tokens} tokens), "
                    f"exceeding budget of {token_budget} tokens."
                ),
                file=server.config_path,
                line=server.line,
                server=server.name,
            )
        )

    return (
        ProbeResult(
            server=server.name,
            ok=noisy_stdout == 0,
            tool_count=len(tools),
            estimated_tokens=est_tokens,
            missing_descriptions=missing_desc,
            stderr_lines=stderr_lines,
            latency_ms=(time.perf_counter() - t0) * 1000,
        ),
        findings,
    )
