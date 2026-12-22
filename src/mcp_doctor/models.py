"""Shared data models for mcp-doctor diagnostics and probe reports."""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class ServerSpec:
    """Normalized representation of a configured MCP server entry."""

    name: str
    client: str
    config_path: str
    command: str | None = None
    args: tuple[str, ...] = ()
    url: str | None = None
    env: dict[str, str] = field(default_factory=dict)
    headers: dict[str, str] = field(default_factory=dict)
    transport_type: str | None = None
    line: int = 1


@dataclass(frozen=True)
class Finding:
    """Single security, schema, portability, or runtime finding."""

    code: str
    severity: str  # "error" | "warning" | "info"
    message: str
    file: str
    line: int = 1
    server: str | None = None

    def to_dict(self) -> dict[str, object]:
        """Serialize finding into a JSON-compatible dictionary."""
        return {
            "code": self.code,
            "severity": self.severity,
            "message": self.message,
            "file": self.file,
            "line": self.line,
            "server": self.server,
        }


@dataclass(frozen=True)
class ProbeResult:
    """Outcome of a live stdio JSON-RPC initialize + tools/list probe."""

    server: str
    ok: bool
    tool_count: int = 0
    estimated_tokens: int = 0
    missing_descriptions: tuple[str, ...] = ()
    stderr_lines: int = 0
    latency_ms: float = 0.0
    error: str | None = None
    protocol_version: str | None = None

    def to_dict(self) -> dict[str, object]:
        """Serialize probe outcome into a JSON-compatible dictionary."""
        return {
            "server": self.server,
            "ok": self.ok,
            "tool_count": self.tool_count,
            "estimated_tokens": self.estimated_tokens,
            "missing_descriptions": list(self.missing_descriptions),
            "stderr_lines": self.stderr_lines,
            "latency_ms": round(self.latency_ms, 2),
            "error": self.error,
            "protocol_version": self.protocol_version,
        }


@dataclass
class AuditReport:
    """Aggregated audit report across discovered or specified MCP configs."""

    configs_checked: list[str] = field(default_factory=list)
    servers: list[ServerSpec] = field(default_factory=list)
    findings: list[Finding] = field(default_factory=list)
    probes: list[ProbeResult] = field(default_factory=list)

    @property
    def has_errors(self) -> bool:
        """Return True if any finding is error severity or a probe failed."""
        return any(f.severity == "error" for f in self.findings) or any(not p.ok for p in self.probes)

    @property
    def has_warnings_or_errors(self) -> bool:
        """Return True if any finding is warning/error severity or a probe failed."""
        return (
            any(f.severity in ("error", "warning") for f in self.findings)
            or any(not p.ok for p in self.probes)
        )

    def to_dict(self) -> dict[str, object]:
        """Serialize complete audit report to JSON-ready structures."""
        return {
            "configs_checked": self.configs_checked,
            "servers_count": len(self.servers),
            "findings": [f.to_dict() for f in self.findings],
            "probes": [p.to_dict() for p in self.probes],
            "summary": {
                "errors": sum(1 for f in self.findings if f.severity == "error"),
                "warnings": sum(1 for f in self.findings if f.severity == "warning"),
                "info": sum(1 for f in self.findings if f.severity == "info"),
                "probes_failed": sum(1 for p in self.probes if not p.ok),
                "total_estimated_tokens": sum(p.estimated_tokens for p in self.probes),
            },
        }
