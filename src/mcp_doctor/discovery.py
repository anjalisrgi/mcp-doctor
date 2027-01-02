"""Discover and parse project-level MCP configurations across major coding clients."""

from __future__ import annotations

import json
from pathlib import Path
import re
import sys

from mcp_doctor.models import Finding, ServerSpec

# Known project-local MCP config paths mapped to (client_name, expected_top_level_key, format).
KNOWN_CONFIG_LAYOUTS: tuple[tuple[str, str, str, str], ...] = (
    (".mcp.json", "claude-code", "mcpServers", "json"),
    (".cursor/mcp.json", "cursor", "mcpServers", "json"),
    (".vscode/mcp.json", "vscode", "servers", "json"),
    (".kiro/settings/mcp.json", "kiro", "mcpServers", "json"),
    (".roo/mcp.json", "roo", "mcpServers", "json"),
    (".agents/mcp_config.json", "antigravity", "mcpServers", "json"),
    ("opencode.json", "opencode", "mcp", "json"),
    (".codex/config.toml", "codex-cli", "mcp_servers", "toml"),
    (".codeium/windsurf/mcp_config.json", "windsurf", "mcpServers", "json"),
    (".zed/settings.json", "zed", "context_servers", "json"),
)


def _find_line_number(raw_text: str, needle: str) -> int:
    """Return 1-based line number of the first occurrence of key `needle`, else 1."""
    escaped = re.escape(needle)
    pattern = re.compile(rf'(?:["\']{escaped}["\']|\bmcp_servers\.{escaped}\b)')
    for lineno, line in enumerate(raw_text.splitlines(), start=1):
        if pattern.search(line):
            return lineno
    return 1


def _strip_toml_comment(line: str) -> str:
    """Strip trailing TOML comments outside quoted strings."""
    in_quote: str | None = None
    escaped = False
    for idx, ch in enumerate(line):
        if in_quote == '"' and ch == "\\" and not escaped:
            escaped = True
            continue
        if ch in ('"', "'") and not escaped:
            if in_quote is None:
                in_quote = ch
            elif in_quote == ch:
                in_quote = None
        elif ch == "#" and in_quote is None:
            return line[:idx]
        escaped = False
    return line


def _parse_toml_value(raw: str) -> object:
    """Parse basic TOML string, string-array, or inline table values (Python 3.10 fallback)."""
    text = raw.strip()
    if text.startswith("["):
        inner = text[1:-1].strip()
        if not inner:
            return []
        return [
            item.strip().strip('"').strip("'")
            for item in re.findall(r'"(?:[^"\\]|\\.)*"|\'[^\']*\'', inner)
        ]
    if text.startswith("{"):
        out: dict[str, str] = {}
        for m in re.finditer(r'([A-Za-z0-9_.-]+)\s*=\s*(?:"([^"]*)"|\'([^\']*)\')', text):
            out[m.group(1)] = m.group(2) if m.group(2) is not None else m.group(3)
        return out
    if (text.startswith('"') and text.endswith('"')) or (text.startswith("'") and text.endswith("'")):
        return text[1:-1]
    return text


def _load_toml(raw_text: str) -> dict[str, object]:
    """Load TOML via stdlib tomllib on 3.11+ or a dependency-free MCP subset parser on 3.10."""
    if sys.version_info >= (3, 11):
        import tomllib

        return tomllib.loads(raw_text)

    root: dict[str, object] = {}
    current_section: dict[str, object] = root
    for raw_line in raw_text.splitlines():
        cleaned = _strip_toml_comment(raw_line).strip()
        if not cleaned:
            continue
        if cleaned.startswith("[") and cleaned.endswith("]"):
            header = cleaned[1:-1].strip()
            target = root
            for part in header.split("."):
                key = part.strip().strip('"').strip("'")
                nxt = target.setdefault(key, {})
                if isinstance(nxt, dict):
                    target = nxt
            current_section = target
            continue
        if "=" in cleaned:
            raw_key, raw_val = cleaned.split("=", 1)
            key = raw_key.strip().strip('"').strip("'")
            current_section[key] = _parse_toml_value(raw_val)
    return root


def _infer_layout(path: Path, root: Path | None = None) -> tuple[str, str, str]:
    """Infer (client, expected_top_level_key, format) from filename/path."""
    rel = path.as_posix()
    if root is not None:
        try:
            rel = path.resolve().relative_to(root.resolve()).as_posix()
        except ValueError:
            rel = path.as_posix()

    for suffix, client, top_key, fmt in KNOWN_CONFIG_LAYOUTS:
        if rel == suffix or rel.endswith("/" + suffix) or path.name == suffix:
            return client, top_key, fmt

    if path.suffix.lower() == ".toml":
        return "codex-cli", "mcp_servers", "toml"
    return "generic", "mcpServers", "json"


def _normalize_entry(
    name: str,
    entry: object,
    *,
    client: str,
    file_label: str,
    raw_text: str,
) -> tuple[ServerSpec | None, list[Finding]]:
    """Convert raw server mapping into ServerSpec plus schema findings."""
    findings: list[Finding] = []
    line = _find_line_number(raw_text, name)
    if not isinstance(entry, dict):
        findings.append(
            Finding(
                code="MCP002",
                severity="error",
                message=f"Server '{name}' entry must be a JSON/TOML object.",
                file=file_label,
                line=line,
                server=name,
            )
        )
        return None, findings

    raw_cmd = entry.get("command")
    raw_args = entry.get("args")
    raw_url = entry.get("url")
    raw_env = entry.get("env") or {}
    raw_headers = entry.get("headers") or {}
    transport_type = entry.get("type")

    command: str | None = None
    args: tuple[str, ...] = ()

    # Opencode encodes command as a list: {"type": "local", "command": ["uvx", "pkg"]}.
    if isinstance(raw_cmd, list):
        if raw_cmd:
            command = str(raw_cmd[0])
            args = tuple(str(x) for x in raw_cmd[1:])
    elif isinstance(raw_cmd, str):
        command = raw_cmd
        if isinstance(raw_args, list):
            args = tuple(str(x) for x in raw_args)
        elif raw_args is not None:
            findings.append(
                Finding(
                    code="MCP002",
                    severity="error",
                    message=f"Server '{name}' has non-list 'args' field.",
                    file=file_label,
                    line=line,
                    server=name,
                )
            )
    elif raw_cmd is not None:
        findings.append(
            Finding(
                code="MCP002",
                severity="error",
                message=f"Server '{name}' has invalid 'command' type.",
                file=file_label,
                line=line,
                server=name,
            )
        )

    url = str(raw_url) if isinstance(raw_url, str) else None
    if command is None and url is None:
        findings.append(
            Finding(
                code="MCP002",
                severity="error",
                message=f"Server '{name}' must define either 'command' or 'url'.",
                file=file_label,
                line=line,
                server=name,
            )
        )

    env = {str(k): str(v) for k, v in raw_env.items()} if isinstance(raw_env, dict) else {}
    headers = (
        {str(k): str(v) for k, v in raw_headers.items()} if isinstance(raw_headers, dict) else {}
    )

    spec = ServerSpec(
        name=name,
        client=client,
        config_path=file_label,
        command=command,
        args=args,
        url=url,
        env=env,
        headers=headers,
        transport_type=str(transport_type) if isinstance(transport_type, str) else None,
        line=line,
    )
    return spec, findings


def discover_config_files(root: Path) -> list[Path]:
    """Find all known project-level MCP configuration files under `root`."""
    found: list[Path] = []
    for rel_path, _, _, _ in KNOWN_CONFIG_LAYOUTS:
        candidate = root / rel_path
        if candidate.is_file():
            found.append(candidate)
    return found


def load_config_file(
    config_path: Path,
    root: Path | None = None,
) -> tuple[list[ServerSpec], list[Finding]]:
    """Parse one MCP configuration file into ServerSpecs and structural findings."""
    file_label = str(config_path)
    if root is not None:
        try:
            file_label = config_path.resolve().relative_to(root.resolve()).as_posix()
        except ValueError:
            file_label = str(config_path)

    client, expected_key, fmt = _infer_layout(config_path, root=root)
    raw_text = config_path.read_text(encoding="utf-8", errors="replace")

    try:
        data = _load_toml(raw_text) if fmt == "toml" else json.loads(raw_text)
    except Exception as exc:
        return [], [
            Finding(
                code="MCP001",
                severity="error",
                message=f"Invalid {fmt.upper()} syntax: {exc}",
                file=file_label,
                line=1,
            )
        ]

    if not isinstance(data, dict):
        return [], [
            Finding(
                code="MCP002",
                severity="error",
                message="Top-level configuration must be an object/table.",
                file=file_label,
                line=1,
            )
        ]

    findings: list[Finding] = []
    servers_obj = data.get(expected_key)

    # Detect common cross-client key mistakes (e.g. `mcpServers` in VS Code or Opencode).
    if servers_obj is None:
        for alt_key in ("mcpServers", "servers", "mcp", "mcp_servers", "context_servers"):
            if alt_key != expected_key and isinstance(data.get(alt_key), dict):
                findings.append(
                    Finding(
                        code="MCP002",
                        severity="warning",
                        message=(
                            f"Client '{client}' expects top-level key '{expected_key}', "
                            f"not '{alt_key}'."
                        ),
                        file=file_label,
                        line=_find_line_number(raw_text, alt_key),
                    )
                )
                servers_obj = data.get(alt_key)
                break

    if servers_obj is None:
        if client in ("opencode", "zed"):
            return [], findings
        findings.append(
            Finding(
                code="MCP002",
                severity="warning",
                message=f"Missing expected top-level '{expected_key}' section.",
                file=file_label,
                line=1,
            )
        )
        return [], findings

    if not isinstance(servers_obj, dict):
        return [], [
            Finding(
                code="MCP002",
                severity="error",
                message=f"'{expected_key}' must map server names to objects.",
                file=file_label,
                line=_find_line_number(raw_text, expected_key),
            )
        ]

    specs: list[ServerSpec] = []
    for name, entry in servers_obj.items():
        spec, entry_findings = _normalize_entry(
            str(name),
            entry,
            client=client,
            file_label=file_label,
            raw_text=raw_text,
        )
        findings.extend(entry_findings)
        if spec is not None:
            specs.append(spec)
    return specs, findings
