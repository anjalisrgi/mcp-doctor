# mcp-doctor

[![CI](https://github.com/anjalisrgi/mcp-doctor/actions/workflows/ci.yml/badge.svg)](https://github.com/anjalisrgi/mcp-doctor/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)

Audit MCP client configurations for credential exposure, dependency risks, and portability issues before starting servers, with optional live stdio probes (`mcp-doctor`).

## Why `mcp-doctor`?

Teams commit `.mcp.json`, `.cursor/mcp.json`, `.vscode/mcp.json`, `.roo/mcp.json`, `.codex/config.toml`, and `opencode.json` files every day — and the same 5 bugs repeatedly break teammates and CI:
1. **Hardcoded API keys** pasted straight into `"env"` or HTTP `"headers"`.
2. **Unpinned `@latest` / unversioned packages** executed automatically via `npx` or `uvx`.
3. **Non-portable local paths** (`/Users/alice/...`, `C:\Users\bob\...`) committed to shared repo configs.
4. **Client schema mismatches** (for example using `"mcpServers"` inside `.vscode/mcp.json`, which expects `"servers"`, or inside `opencode.json`, which expects `"mcp"`).
5. **Silent handshake failures & tool token bloat** — stdio servers printing logs to `stdout` (corrupting JSON-RPC) or exposing 60+ huge tool definitions that consume thousands of context tokens before the first prompt.

## Why `mcp-doctor` vs Existing Tools?

- **Why not `MCP Inspector` alone?** `MCP Inspector` is designed for interactive and automated MCP server debugging. `mcp-doctor` is a pre-flight **configuration quality gate** that audits configs across **10 AI client formats** before starting servers — catching hardcoded secrets, unpinned packages, portability bugs, and schema mismatches in pull requests, with optional staged stdio probes for stdout framing, `tools/list` validation, handshake latency (`latency_ms`), and token-budget guardrails.
- **Why not generic JSON/secret scanners?** Standard JSON linters don't validate client-specific top-level keys (`.vscode/mcp.json` expects `servers`, `opencode.json` expects `mcp`, `.mcp.json` expects `mcpServers`, Codex expects TOML `[mcp_servers.*]`).
- **Who should use it:** Platform engineering, DevSecOps, and QA teams managing shared MCP configs across developer IDEs and CI.

## Supported MCP Clients

`mcp-doctor check` automatically discovers and audits:
- **Claude Code** (`.mcp.json`)
- **Cursor** (`.cursor/mcp.json`)
- **VS Code** (`.vscode/mcp.json`)
- **Kiro** (`.kiro/settings/mcp.json`)
- **Roo Code** (`.roo/mcp.json`)
- **Antigravity** (`.agents/mcp_config.json`)
- **Opencode** (`opencode.json`)
- **OpenAI Codex CLI** (`.codex/config.toml`)
- **Windsurf** (`.codeium/windsurf/mcp_config.json`)
- **Zed** (`.zed/settings.json`)

## Diagnostic Rules

| Code | Severity | What it catches |
|---|---|---|
| `MCP001` | error | Invalid JSON or TOML syntax in MCP config |
| `MCP002` | error/warning | Wrong top-level key for the client, or missing `command` / `url` |
| `MCP003` | error/warning | Hardcoded API keys/tokens or non-placeholder literals in `env`, `headers`, or `args` (masked output) |
| `MCP004` | warning | Unpinned `@latest` or unversioned `npx` / `uvx` / `bunx` package spec |
| `MCP005` | warning | Machine-specific `/Users/...`, `/home/...`, or `C:\Users\...` paths in shared configs |
| `MCP006` | error | Plaintext `http://` URL on a non-localhost remote MCP server |
| `MCP007` | warning | Missing local command executable or binary not found on `PATH` |
| `MCP008` | error/warning | Opt-in `--probe`: stdout JSON-RPC framing noise, failed/unsupported `initialize`, missing or errored `tools/list`, missing tool descriptions, or token budget overrun |

## Installation

*(PyPI package name: `mcp-probe-doctor` via [publish.yml](.github/workflows/publish.yml); CLI command: `mcp-doctor`)*

```bash
pip install mcp-probe-doctor
```

Or install directly from the `v0.3.0` GitHub Release:

```bash
pip install git+https://github.com/anjalisrgi/mcp-doctor.git@v0.3.0
```

Or run without installing globally via `uvx`:

```bash
uvx --from git+https://github.com/anjalisrgi/mcp-doctor.git@v0.3.0 mcp-doctor --help
```

Or run the zero-setup offline demo (catches config leaks + runs the local MCP Compatibility Observatory):

```bash
mcp-doctor demo --html observatory.html
```

From a local checkout:

```bash
pip install -e .
```

## Usage

### Audit all discovered MCP configs in a repo
```bash
mcp-doctor check .
mcp-doctor check . --strict --json
```

### Run bounded live stdio handshake, Observatory & context token-budget probes
```bash
mcp-doctor check . --probe --token-budget 4000 --max-output-bytes 1048576 --max-stderr-bytes 65536
mcp-doctor observatory --html docs/observatory.html
```

Example output (`mcp-doctor check` on a repo with a leaked token, an unpinned `@latest` server, and a non-portable home path):
```text
Checked 1 config file(s), 2 server(s).
[ERROR] .mcp.json:1 [github] MCP003: Server 'github' hardcodes GitHub token in env['GITHUB_TOKEN'] ([REDACTED]); reference an environment variable instead.
[WARNING] .mcp.json:1 [github] MCP004: Server 'github' runs unpinned package '@modelcontextprotocol/server-github@latest' via 'npx'; pin an exact version to prevent supply-chain drift.
[WARNING] .mcp.json:1 [local_db] MCP005: Server 'local_db' uses machine-specific home path '/Users/alice/dev.db'; use relative paths or PATH commands for shared configs.
```

### Real-World Config Examples

- Audit VS Code (`.vscode/mcp.json`), Cursor (`.cursor/mcp.json`), Claude Code (`.mcp.json`), OpenAI Codex (`.codex/config.toml`), and Opencode (`opencode.json`) together in CI using `--format github`.
- Probe an MCP stdio server and warn if its `tools/list` response exceeds 4,000 estimated tokens:
```bash
mcp-doctor check . --probe --token-budget 4000
```

### Sample `--json` Audit Report

```json
{
  "configs_checked": [".mcp.json"],
  "servers_count": 1,
  "findings": [
    {
      "code": "MCP004",
      "severity": "warning",
      "message": "Server 'docs' runs unpinned package 'docs-mcp@latest' via 'npx'; pin an exact version to prevent supply-chain drift.",
      "file": ".mcp.json",
      "line": 1,
      "server": "docs"
    }
  ],
  "probes": [],
  "summary": {
    "errors": 0,
    "warnings": 1,
    "info": 0,
    "probes_failed": 0,
    "total_estimated_tokens": 0
  }
}
```

## Client Compatibility Matrix

| AI Tool | Config Path | Expected Top-Level Key | Syntax |
|---|---|---|---|
| Claude Code | `.mcp.json` | `mcpServers` | JSON |
| Cursor | `.cursor/mcp.json` | `mcpServers` | JSON |
| VS Code | `.vscode/mcp.json` | `servers` | JSON |
| Kiro | `.kiro/settings/mcp.json` | `mcpServers` | JSON |
| Roo Code | `.roo/mcp.json` | `mcpServers` | JSON |
| Antigravity | `.agents/mcp_config.json` | `mcpServers` | JSON |
| Opencode | `opencode.json` | `mcp` | JSON |
| OpenAI Codex CLI | `.codex/config.toml` | `[mcp_servers.*]` | TOML |
| Windsurf | `.codeium/windsurf/mcp_config.json` | `mcpServers` | JSON |
| Zed | `.zed/settings.json` | `context_servers` | JSON |

## Safe Execution Guidance for Untrusted Configs

- **Default (`mcp-doctor check` without `--probe`) is read-only:** It parses config JSON/TOML without spawning child processes or executing configured binaries. Use `--no-binary-check` in untrusted PR CI jobs when inspecting external contributions.
- **Only enable `--probe` in trusted environments:** `--probe` launches the configured stdio subprocess to perform `initialize` and `tools/list`. Do not run `--probe` on unreviewed third-party PR configs outside an isolated sandbox.

## Architecture

```mermaid
flowchart LR
    CLI["cli.py (check / scan / --probe)"] --> DISC["discovery.py (JSON & TOML client loaders)"]
    DISC --> SPEC["models.py (ServerSpec, Finding, ProbeResult)"]
    SPEC --> RULES["rules.py (MCP001-MCP007 static checks)"]
    CLI -->|"opt-in --probe"| PROBE["probe.py (stdio JSON-RPC initialize & tools/list + token estimate)"]
    RULES --> REPORT["AuditReport (text / json / github)"]
    PROBE --> REPORT
```

## Design Decisions, Architecture & Documentation

- [Architecture Overview](docs/architecture.md) · [Design Decisions (ADRs)](docs/design-decisions.md) · [Failure Modes](docs/failure-modes.md) · [Limitations](docs/limitations.md) · [Sample HTML Observatory](docs/observatory.html)
- **Zero runtime dependencies (`tomllib`, `json`, `subprocess`, `argparse`):** Installs cleanly in restricted CI runners and `uvx` without third-party dependency conflicts; TOML parsing assumes Python 3.11+ stdlib `tomllib` (`.codex/config.toml` falls back gracefully on 3.10 when omitted).
- **Opt-in bounded live probing (`--probe` + `ProbeLimits` + `open_stdio_session`):** Static checks never execute configured MCP server binaries by default; server processes are spawned only when `--probe` is explicitly requested, using a minimal isolated environment by default (`--env-allowlist` / `--inherit-env`), redacted error diagnostics, a strict shared overall deadline across `initialize` -> `notifications/initialized` -> paginated `tools/list`, partial-JSON/duplicate-ID guards, persistent `StdioMCPSession` reuse (`open_stdio_session`), and `ProbeLimits` byte/line/page/tool caps with cross-platform process-tree cleanup.
- **Mask-first credential reporting:** Detected tokens (`MCP003`) default to `[REDACTED]` (with opt-in `mode="partial"`) before formatting terminal, JSON, or GitHub Actions annotations.
- **Scheduled & release macOS CI gate:** Runs Ubuntu/Windows across Python `3.10`–`3.13` on every PR and runs `macos-check.yml` weekly plus on releases/tags.

## Performance & Probe Benchmarks

Measured locally on Python 3.12.10 (Windows 11) using [`benchmarks/run_probe_benchmark.py`](benchmarks/run_probe_benchmark.py) (raw report in [`benchmarks/results/probe_benchmark_report.json`](benchmarks/results/probe_benchmark_report.json)):

- **Measurement methodology:** `cold_startup` (`3` uncached process spawns) and `repeated_startup` (`30` fresh process spawns) measure full subprocess spawn + MCP `initialize` + `tools/list` + teardown, whereas `warm_request` measures **`1,000`** consecutive `tools/list` RPCs over one persistent `open_stdio_session` (which eliminates OS process-creation variance).

| Metric | Measured Result |
|---|---|
| Unit test suite (`python -X warn_default_encoding -W error::EncodingWarning -W error::ResourceWarning -m unittest discover -s tests -v`) | **41 passed in 18.54s** (`0` resource/encoding warnings) |
| Cold startup probe (`3` fresh spawns) | **112.60 ms** median |
| Repeated fresh-process startups (`30` spawns) | **101.68 ms** median · **128.65 ms** nearest-rank `p95` (**48.51 KiB** peak, `+17.12 KiB` traced delta) |
| Persistent-session warm `tools/list` (`1,000` requests on `open_stdio_session`) | **1.498 ms** median · **1.859 ms** nearest-rank `p95` (**107.35 KiB** peak, **0** crashes, **0** deadline violations) |
| 250-tool live `tools/list` manifest probe | **182.94 ms** (**351.03 KiB** peak, `8,383` estimated tokens) |
| Process-tree timeout cleanup & flood-limit kill | **1809.80 ms** timeout (`1.8s` limit) · **159.71 ms** flood (**17.92 KiB** peak, **0** orphan processes) |
| Cross-platform CI coverage | Ubuntu & Windows (`3.10`–`3.13`) on every PR via `ci.yml`; macOS weekly & release via `macos-check.yml` |
| MCP Compatibility Observatory (`mcp-doctor observatory`) | **9 / 9** reference behaviors verified |

### Scan specific files (CI / pre-commit)
```bash
mcp-doctor scan .mcp.json .cursor/mcp.json --no-binary-check --format github
```

## Pre-commit Hook

```yaml
repos:
  - repo: https://github.com/anjalisrgi/mcp-doctor
    rev: v0.3.0
    hooks:
      - id: mcp-doctor
```

## GitHub Actions

```yaml
- uses: anjalisrgi/mcp-doctor@v0.3.0
  with:
    path: .
    strict: "true"
```

## Tests

```bash
python -X warn_default_encoding -W error::EncodingWarning -m unittest discover -s tests -v
```

## Contributing & License

See [CONTRIBUTING.md](CONTRIBUTING.md). Licensed under the [MIT License](LICENSE).
