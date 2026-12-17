"""Static security, portability, and runtime-readiness audit rules for MCP servers."""

from __future__ import annotations

import os
from pathlib import Path
import re
import shutil
from urllib.parse import urlparse

from mcp_doctor.discovery import discover_config_files, load_config_file
from mcp_doctor.models import AuditReport, Finding, ServerSpec

_SECRET_RULES: tuple[tuple[str, str, re.Pattern[str]], ...] = (
    ("Anthropic API key", "sk-ant", re.compile(r"sk-ant-[A-Za-z0-9_-]{16,}")),
    ("OpenAI API key", "sk-", re.compile(r"sk-(?:proj-)?[A-Za-z0-9_-]{20,}")),
    (
        "GitHub token",
        "gh*",
        re.compile(r"(?:gh[pousr]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,})"),
    ),
    ("AWS access key", "AKIA", re.compile(r"AKIA[0-9A-Z]{16}")),
    ("Google API key", "AIza", re.compile(r"AIza[0-9A-Za-z_-]{30,}")),
    ("Stripe live key", "sk_live", re.compile(r"(?:sk|rk)_live_[0-9A-Za-z]{16,}")),
    ("Slack token", "xox", re.compile(r"xox[baprs]-[0-9A-Za-z-]{16,}")),
)

_SENSITIVE_KEY_PARTS = ("SECRET", "TOKEN", "KEY", "PASSWORD", "PASSWD", "AUTH", "CREDENTIAL")
_PLACEHOLDER_MARKERS = ("example", "placeholder", "changeme", "your_", "your-", "<your", "dummy")
_ENV_REF_PATTERN = re.compile(r"^\$\{?(?:env:)?[A-Za-z_][A-Za-z0-9_]*\}?$")

_NPX_PACKAGE_SPEC = re.compile(r"^(@[^/]+/[^@]+|[^@-][^@]*)$")
_HOME_PATH_PATTERN = re.compile(
    r"^(?:/Users/[^/]+|/home/[^/]+|[A-Za-z]:[/\\]Users[/\\][^/\\]+)(?:[/\\].*)?$"
)
_WINDOWS_DRIVE_PATTERN = re.compile(r"^[A-Za-z]:[/\\]")


def mask_secret(value: str) -> str:
    """Mask credential strings so diagnostics never leak raw secrets."""
    if len(value) <= 10:
        return "*" * len(value)
    return f"{value[:6]}...{value[-4:]}"


def _looks_like_placeholder_or_ref(value: str) -> bool:
    """Return True if a value is empty, a template placeholder, or an env var reference."""
    stripped = value.strip()
    if not stripped:
        return True
    if _ENV_REF_PATTERN.match(stripped):
        return True
    if "${input:" in stripped:
        return True
    lowered = stripped.lower()
    return any(marker in lowered for marker in _PLACEHOLDER_MARKERS)


def _find_secret_in_text(text: str) -> tuple[str, str] | None:
    """Return (label, matched_token) if a credential signature appears in text."""
    if _looks_like_placeholder_or_ref(text):
        return None
    for label, _, pattern in _SECRET_RULES:
        m = pattern.search(text)
        if m:
            return label, m.group(0)
    return None


def _check_secrets(server: ServerSpec) -> list[Finding]:
    """Flag hardcoded credentials or sensitive literals in env, headers, and args."""
    findings: list[Finding] = []
    for key, val in server.env.items():
        hit = _find_secret_in_text(val)
        if hit:
            label, token = hit
            findings.append(
                Finding(
                    code="MCP003",
                    severity="error",
                    message=(
                        f"Server '{server.name}' hardcodes {label} in env['{key}'] "
                        f"({mask_secret(token)}); reference an environment variable instead."
                    ),
                    file=server.config_path,
                    line=server.line,
                    server=server.name,
                )
            )
            continue

        if any(part in key.upper() for part in _SENSITIVE_KEY_PARTS) and not _looks_like_placeholder_or_ref(val):
            findings.append(
                Finding(
                    code="MCP003",
                    severity="warning",
                    message=(
                        f"Server '{server.name}' defines non-placeholder literal in sensitive "
                        f"env['{key}'] ({mask_secret(val)})."
                    ),
                    file=server.config_path,
                    line=server.line,
                    server=server.name,
                )
            )

    for header, val in server.headers.items():
        cleaned = val.removeprefix("Bearer ").strip()
        hit = _find_secret_in_text(cleaned)
        if hit or (
            header.lower() in ("authorization", "x-api-key")
            and not _looks_like_placeholder_or_ref(cleaned)
        ):
            findings.append(
                Finding(
                    code="MCP003",
                    severity="error",
                    message=(
                        f"Server '{server.name}' embeds a literal credential in headers['{header}'] "
                        f"({mask_secret(cleaned)})."
                    ),
                    file=server.config_path,
                    line=server.line,
                    server=server.name,
                )
            )

    for arg in server.args:
        hit = _find_secret_in_text(arg)
        if hit:
            label, token = hit
            findings.append(
                Finding(
                    code="MCP003",
                    severity="error",
                    message=(
                        f"Server '{server.name}' passes {label} in CLI args ({mask_secret(token)})."
                    ),
                    file=server.config_path,
                    line=server.line,
                    server=server.name,
                )
            )
    return findings


def _check_supply_chain(server: ServerSpec) -> list[Finding]:
    """Flag unpinned npx/uvx package invocations such as @latest or unversioned packages."""
    if not server.command:
        return []
    cmd_name = Path(server.command).name.lower()
    if cmd_name in ("cmd", "cmd.exe") and "/c" in [a.lower() for a in server.args]:
        idx = [a.lower() for a in server.args].index("/c")
        if idx + 1 < len(server.args):
            cmd_name = Path(server.args[idx + 1]).name.lower()
            pkg_args = server.args[idx + 2 :]
        else:
            pkg_args = ()
    else:
        pkg_args = server.args

    if cmd_name not in ("npx", "npx.cmd", "uvx", "bunx"):
        return []

    package_token = next((a for a in pkg_args if not a.startswith("-")), None)
    if package_token is None:
        return []

    if "@latest" in package_token or (
        cmd_name.startswith("npx") and _NPX_PACKAGE_SPEC.match(package_token)
    ):
        return [
            Finding(
                code="MCP004",
                severity="warning",
                message=(
                    f"Server '{server.name}' runs unpinned package '{package_token}' via "
                    f"'{cmd_name}'; pin an exact version to prevent supply-chain drift."
                ),
                file=server.config_path,
                line=server.line,
                server=server.name,
            )
        ]
    return []


def _check_portability(server: ServerSpec) -> list[Finding]:
    """Flag user-specific absolute paths in shared repository configs."""
    findings: list[Finding] = []
    candidates = ([server.command] if server.command else []) + list(server.args)
    for token in candidates:
        if _HOME_PATH_PATTERN.match(token):
            findings.append(
                Finding(
                    code="MCP005",
                    severity="warning",
                    message=(
                        f"Server '{server.name}' uses machine-specific home path '{token}'; "
                        "use relative paths or PATH commands for shared configs."
                    ),
                    file=server.config_path,
                    line=server.line,
                    server=server.name,
                )
            )
            break
    return findings


def _check_transport_security(server: ServerSpec) -> list[Finding]:
    """Flag remote HTTP endpoints that do not use TLS (except localhost/loopback)."""
    if not server.url:
        return []
    parsed = urlparse(server.url)
    host = (parsed.hostname or "").lower()
    if parsed.scheme == "http" and host not in ("localhost", "127.0.0.1", "::1"):
        return [
            Finding(
                code="MCP006",
                severity="error",
                message=(
                    f"Server '{server.name}' uses insecure plaintext HTTP URL '{server.url}'; "
                    "use HTTPS for non-local MCP servers."
                ),
                file=server.config_path,
                line=server.line,
                server=server.name,
            )
        ]
    return []


def _is_path_like(command: str) -> bool:
    """Return True if command specifies a path rather than a bare executable name."""
    return "/" in command or "\\" in command or bool(_WINDOWS_DRIVE_PATTERN.match(command))


def _check_binary_availability(server: ServerSpec) -> list[Finding]:
    """Check whether the configured stdio command exists on the current machine."""
    if not server.command:
        return []
    if _ENV_REF_PATTERN.match(server.command):
        return []

    if _is_path_like(server.command):
        if Path(server.command).exists():
            return []
        return [
            Finding(
                code="MCP007",
                severity="warning",
                message=f"Server '{server.name}' executable path does not exist: '{server.command}'.",
                file=server.config_path,
                line=server.line,
                server=server.name,
            )
        ]

    if shutil.which(server.command) is None and not (os.name == "nt" and shutil.which(f"{server.command}.cmd")):
        return [
            Finding(
                code="MCP007",
                severity="warning",
                message=f"Server '{server.name}' command '{server.command}' was not found on PATH.",
                file=server.config_path,
                line=server.line,
                server=server.name,
            )
        ]
    return []


def audit_servers(
    servers: list[ServerSpec],
    *,
    check_binaries: bool = True,
) -> list[Finding]:
    """Evaluate all static security, schema, and portability rules for normalized servers."""
    findings: list[Finding] = []
    for server in servers:
        findings.extend(_check_secrets(server))
        findings.extend(_check_supply_chain(server))
        findings.extend(_check_portability(server))
        findings.extend(_check_transport_security(server))
        if check_binaries:
            findings.extend(_check_binary_availability(server))
    return findings


def audit_workspace(
    root: Path,
    *,
    files: list[Path] | None = None,
    check_binaries: bool = True,
) -> AuditReport:
    """Audit discovered (or explicitly passed) MCP config files under `root`."""
    report = AuditReport()
    targets = files if files is not None else discover_config_files(root)

    for config_path in targets:
        try:
            label = config_path.resolve().relative_to(root.resolve()).as_posix()
        except ValueError:
            label = str(config_path)
        report.configs_checked.append(label)
        specs, load_findings = load_config_file(config_path, root=root)
        report.servers.extend(specs)
        report.findings.extend(load_findings)

    report.findings.extend(audit_servers(report.servers, check_binaries=check_binaries))
    return report
