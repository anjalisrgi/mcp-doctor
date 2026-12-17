"""Command-line interface for mcp-doctor."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

from mcp_doctor import __version__
from mcp_doctor.models import AuditReport, Finding
from mcp_doctor.probe import probe_stdio_server
from mcp_doctor.rules import audit_workspace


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
        for server in report.servers:
            if server.command is None:
                continue
            probe_res, probe_findings = probe_stdio_server(
                server,
                timeout_seconds=args.timeout,
                token_budget=args.token_budget,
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
    else:
        print(_format_text_report(report))

    return _exit_code(report, args.strict)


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
        choices=("text", "json", "github"),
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
        choices=("text", "json", "github"),
        default="text",
        help="Output format (default: text)",
    )
    scan_p.set_defaults(func=_cmd_check)

    return parser


def main(argv: list[str] | None = None) -> int:
    """CLI entry point returning process exit code."""
    parser = build_parser()
    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
