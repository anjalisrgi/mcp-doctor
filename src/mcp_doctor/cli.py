"""Command-line interface for mcp-doctor."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

from mcp_doctor import __version__
from mcp_doctor.models import AuditReport, Finding, ServerSpec
from mcp_doctor.observatory import (
    format_observatory_text,
    render_observatory_html,
    run_observatory,
)
from mcp_doctor.probe import ProbeLimits, probe_stdio_server
from mcp_doctor.rules import audit_servers, audit_workspace


def _format_text_report(report: AuditReport) -> str:
    """Format an audit report for human-readable terminal display."""
    lines = [
        f"Checked {len(report.configs_checked)} config file(s), {len(report.servers)} server(s)."
    ]
    if report.probes:
        for probe in report.probes:
            status = "OK" if probe.ok else f"FAILED ({probe.error})"
            lines.append(
                f"Probe [{probe.server}]: {status} "
                f"({probe.tool_count} tools, ~{probe.estimated_tokens} tokens)"
            )
    if not report.findings:
        lines.append("No issues found.")
        return "\n".join(lines)

    for item in report.findings:
        srv = f" [{item.server}]" if item.server else ""
        lines.append(
            f"[{item.severity.upper()}] {item.file}:{item.line}{srv} {item.code}: {item.message}"
        )
    return "\n".join(lines)


def _escape_github_data(text: str) -> str:
    """Escape GitHub Actions annotation message text."""
    return text.replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A")


def _format_github_annotations(findings: list[Finding]) -> str:
    """Format findings as GitHub Actions inline workflow annotations."""
    lines = []
    for item in findings:
        level = (
            "error"
            if item.severity == "error"
            else ("warning" if item.severity == "warning" else "notice")
        )
        escaped_file = item.file.replace("%", "%25").replace(",", "%2C").replace(":", "%3A")
        msg = _escape_github_data(f"[{item.code}] {item.message}")
        lines.append(f"::{level} file={escaped_file},line={item.line}::{msg}")
    return "\n".join(lines)


def _escape_markdown_cell(text: str) -> str:
    """Escape pipes and newlines for Markdown table cells."""
    return text.replace("|", r"\|").replace("\r\n", "<br>").replace("\r", "<br>").replace("\n", "<br>")


def _format_markdown_report(report: AuditReport) -> str:
    """Format an audit report as a GitHub-flavored Markdown report."""
    lines = [
        "### mcp-doctor Audit",
        "",
        f"Checked {len(report.configs_checked)} config file(s), {len(report.servers)} server(s).",
    ]
    if report.probes:
        lines.append("")
        lines.append("| Server | Status | Tools | Est. Tokens |")
        lines.append("| --- | --- | ---: | ---: |")
        for probe in report.probes:
            status = "OK" if probe.ok else f"FAILED ({_escape_markdown_cell(str(probe.error))})"
            lines.append(
                f"| {_escape_markdown_cell(probe.server)} | {status} | {probe.tool_count} | ~{probe.estimated_tokens} |"
            )
    if not report.findings:
        lines.append("")
        lines.append("No issues found.")
        return "\n".join(lines)

    lines.append("")
    lines.append("| Severity | Location | Server | Code | Message |")
    lines.append("| --- | --- | --- | --- | --- |")
    for item in report.findings:
        srv = _escape_markdown_cell(item.server) if item.server else "-"
        loc = _escape_markdown_cell(f"{item.file}:{item.line}")
        msg = _escape_markdown_cell(item.message)
        lines.append(
            f"| {item.severity.upper()} | `{loc}` | {srv} | `{_escape_markdown_cell(item.code)}` | {msg} |"
        )
    return "\n".join(lines)


def _resolve_format(args: argparse.Namespace) -> str:
    """Resolve output format honoring both --json and --format."""
    if getattr(args, "json", False):
        return "json"
    return getattr(args, "format", "text")


def _exit_code(report: AuditReport, strict: bool) -> int:
    """Compute CLI exit code from findings and --strict mode."""
    if strict:
        return 1 if report.has_warnings_or_errors else 0
    return 1 if report.has_errors else 0


def _cmd_check(args: argparse.Namespace) -> int:
    """Run static audit across discovered MCP configs under workspace root."""
    root = Path(args.path).resolve()
    if not root.exists():
        print(f"Error: path does not exist: {root}", file=sys.stderr)
        return 2

    files = [Path(f) for f in args.files] if getattr(args, "files", None) else None
    if files is not None:
        missing = [f for f in files if not f.exists()]
        if missing:
            print(f"Error: file not found: {missing[0]}", file=sys.stderr)
            return 2

    report = audit_workspace(root, files=files, check_binaries=not args.no_binary_check)
    if args.probe:
        allowlist = tuple(
            item.strip()
            for raw in getattr(args, "env_allowlist", [])
            for item in raw.split(",")
            if item.strip()
        )
        limits = ProbeLimits(
            timeout_seconds=args.timeout,
            max_output_bytes=args.max_output_bytes,
            max_stderr_bytes=args.max_stderr_bytes,
            max_line_bytes=args.max_line_bytes,
            max_pages=args.max_pages,
            max_tools=args.max_tools,
            env_policy="inherit" if getattr(args, "inherit_env", False) else "isolated",
            env_allowlist=allowlist,
        )
        for server in report.servers:
            if server.command is None:
                continue
            probe_res, probe_findings = probe_stdio_server(
                server,
                token_budget=args.token_budget,
                limits=limits,
            )
            report.probes.append(probe_res)
            report.findings.extend(probe_findings)

    fmt = _resolve_format(args)
    if fmt == "json":
        print(json.dumps(report.to_dict(), indent=2))
    elif fmt == "github":
        annotations = _format_github_annotations(report.findings)
        if annotations:
            print(annotations)
    elif fmt == "markdown":
        print(_format_markdown_report(report))
    else:
        print(_format_text_report(report))

    return _exit_code(report, args.strict)


def _cmd_observatory(args: argparse.Namespace) -> int:
    """Run local reference MCP compatibility matrix and optional HTML report."""
    entries = run_observatory()
    if getattr(args, "html", None):
        html_path = Path(args.html)
        html_path.write_text(render_observatory_html(entries), encoding="utf-8")
    if getattr(args, "json", False):
        print(json.dumps({"profiles": [e.to_dict() for e in entries]}, indent=2))
    else:
        print(format_observatory_text(entries))
        if getattr(args, "html", None):
            print(f"\nWrote HTML Observatory dashboard: {args.html}")
    return 0 if all(e.matched_expectation for e in entries) else 1


def _cmd_demo(args: argparse.Namespace) -> int:
    """Run a 5-second offline demonstration of static config catching + Observatory."""
    sample_servers = [
        ServerSpec(
            name="leaked-github",
            client="claude-code",
            config_path=".mcp.json",
            command="npx",
            args=("-y", "@modelcontextprotocol/server-github@latest"),
            env={"GITHUB_TOKEN": "".join(["gh", "p_", "DemoSecretTokenValue1234567890"])},
        ),
        ServerSpec(
            name="portable-local",
            client="cursor",
            config_path=".cursor/mcp.json",
            command="/Users/alice/.local/bin/my-mcp",
        ),
    ]
    findings = audit_servers(sample_servers, check_binaries=False)
    print("=== Before vs After mcp-doctor Pre-Flight Gate ===")
    print("Without mcp-doctor: invalid config shipped until runtime server failure.")
    print(f"With mcp-doctor   : caught {len(findings)} config issue(s) before launching servers:")
    for item in findings:
        print(f"  [{item.severity.upper()}] {item.server} ({item.code}): {item.message}")
    print("")
    entries = run_observatory()
    print(format_observatory_text(entries))
    if getattr(args, "html", None):
        Path(args.html).write_text(render_observatory_html(entries), encoding="utf-8")
        print(f"\nWrote demo HTML dashboard: {args.html}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    """Build top-level mcp-doctor CLI parser."""
    parser = argparse.ArgumentParser(
        prog="mcp-doctor",
        description="Audit MCP configs for leaked credentials, unpinned servers, portability bugs, and tool token overhead.",
    )
    parser.add_argument("--version", action="version", version=f"mcp-doctor {__version__}")
    subparsers = parser.add_subparsers(dest="command", required=True)

    check_p = subparsers.add_parser(
        "check",
        help="Discover and audit MCP config files in a repository.",
    )
    check_p.add_argument("path", nargs="?", default=".", help="Workspace root directory (default: .)")
    check_p.add_argument("--strict", action="store_true", help="Exit 1 on warnings as well as errors")
    check_p.add_argument("--no-binary-check", action="store_true", help="Skip checking if commands exist on PATH")
    check_p.add_argument("--probe", action="store_true", help="Run opt-in live stdio initialize + tools/list probe")
    check_p.add_argument("--timeout", type=float, default=5.0, help="Timeout per probed stdio server in seconds")
    check_p.add_argument(
        "--token-budget",
        type=int,
        default=4000,
        help="Warn if a probed server's tool schemas exceed this token estimate",
    )
    check_p.add_argument("--json", action="store_true", help="Output JSON report")
    check_p.add_argument(
        "--format",
        choices=("text", "json", "github", "markdown"),
        default="text",
        help="Output format (default: text)",
    )
    check_p.set_defaults(func=_cmd_check)

    scan_p = subparsers.add_parser(
        "scan",
        help="Audit specific MCP config file(s) (ideal for pre-commit).",
    )
    scan_p.add_argument("files", nargs="+", help="Config file path(s) to audit")
    scan_p.add_argument("--path", default=".", help="Workspace root for relative paths (default: .)")
    scan_p.add_argument("--strict", action="store_true", help="Exit 1 on warnings as well as errors")
    scan_p.add_argument("--no-binary-check", action="store_true", help="Skip checking if commands exist on PATH")
    scan_p.add_argument("--probe", action="store_true", help="Run opt-in live stdio initialize + tools/list probe")
    scan_p.add_argument("--timeout", type=float, default=5.0, help="Timeout per probed stdio server in seconds")
    scan_p.add_argument("--token-budget", type=int, default=4000, help="Warn if tool schemas exceed token estimate")
    scan_p.add_argument("--json", action="store_true", help="Output JSON report")
    scan_p.add_argument(
        "--format",
        choices=("text", "json", "github", "markdown"),
        default="text",
        help="Output format (default: text)",
    )
    scan_p.set_defaults(func=_cmd_check)

    for sub_parser in (check_p, scan_p):
        sub_parser.add_argument("--max-output-bytes", type=int, default=1_048_576, help="Max total stdout bytes during --probe")
        sub_parser.add_argument("--max-stderr-bytes", type=int, default=65_536, help="Max stderr bytes during --probe")
        sub_parser.add_argument("--max-line-bytes", type=int, default=262_144, help="Max bytes per stdout/stderr line during --probe")
        sub_parser.add_argument("--max-pages", type=int, default=100, help="Max tools/list pagination pages during --probe")
        sub_parser.add_argument("--max-tools", type=int, default=10_000, help="Max tools allowed during --probe")
        sub_parser.add_argument(
            "--inherit-env",
            action="store_true",
            help="Inherit parent environment instead of minimal isolated baseline during --probe",
        )
        sub_parser.add_argument(
            "--env-allowlist",
            action="append",
            default=[],
            help="Parent env var name (or comma-separated list) explicitly forwarded during isolated --probe",
        )

    obs_p = subparsers.add_parser(
        "observatory",
        help="Run MCP Compatibility Observatory against versioned reference server fixtures.",
    )
    obs_p.add_argument("--json", action="store_true", help="Emit JSON matrix")
    obs_p.add_argument("--html", default=None, help="Write standalone HTML Observatory dashboard")
    obs_p.set_defaults(func=_cmd_observatory)

    demo_p = subparsers.add_parser(
        "demo",
        help="Run a quick offline demo without external MCP servers or API keys.",
    )
    demo_p.add_argument("--html", default=None, help="Optional HTML dashboard output file")
    demo_p.set_defaults(func=_cmd_demo)

    return parser


def main(argv: list[str] | None = None) -> int:
    """CLI entry point returning process exit code."""
    parser = build_parser()
    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
