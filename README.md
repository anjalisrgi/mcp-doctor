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

- **Why not `MCP Inspector` alone?** `MCP Inspector` is designed for interactive and automated MCP server debugging. `mcp-doctor` is a pre-flight **configuration quality gate** that audits configs across **8 AI client formats** before starting servers — catching hardcoded secrets, unpinned packages, portability bugs, and schema mismatches in pull requests, with optional staged stdio probes for stdout framing, `tools/list` validation, handshake latency (`latency_ms`), and token-budget guardrails.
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

Install directly from the `v0.2.0` GitHub Release:

```bash
pip install git+https://github.com/anjalisrgi/mcp-doctor.git@v0.2.0
```

Or run without installing globally via `uvx`:

```bash
uvx --from git+https://github.com/anjalisrgi/mcp-doctor.git@v0.2.0 mcp-doctor --help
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

### Run opt-in live stdio handshake & context token-budget probe
```bash
mcp-doctor check . --probe --token-budget 4000
```

Example output (`mcp-doctor check` on a repo with a leaked token, an unpinned `@latest` server, and a non-portable home path):
```text
Checked 1 config file(s), 2 server(s).
[ERROR] .mcp.json:1 [github] MCP003: Server 'github' hardcodes GitHub token in env['GITHUB_TOKEN'] (ghp_12...1234); reference an environment variable instead.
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

## Design Decisions & Limitations

- **Zero runtime dependencies (`tomllib`, `json`, `subprocess`, `argparse`):** Installs cleanly in restricted CI runners and `uvx` without third-party dependency conflicts; TOML parsing assumes Python 3.11+ stdlib `tomllib` (`.codex/config.toml` falls back gracefully on 3.10 when omitted).
- **Opt-in live probing (`--probe`):** Static checks never execute configured MCP server binaries by default; server processes are spawned only when `--probe` is explicitly requested, using a staged `initialize` → `notifications/initialized` → paginated `tools/list` handshake with bounded timeouts and child-process cleanup.
- **Mask-first credential reporting:** Detected tokens (`MCP003`) are redacted to short prefixes/suffixes before formatting terminal, JSON, or GitHub Actions annotations.
- **Latency & token measurements:** Live `--probe` validates `protocolVersion`, requires valid `tools/list` responses for tool-advertising servers, records round-trip duration (`latency_ms`), and computes deterministic token estimates (`~4` chars/token) without downloading external tokenizers.

## Performance & Test Coverage

Measured locally on Python 3.12.10 (Windows 11, 3 warmup + 20 timed trials):

| Metric | Measured Result |
|---|---|
| Unit test suite (`python -X warn_default_encoding -W error::EncodingWarning -W error::ResourceWarning -m unittest discover -s tests -v`) | **19 passed in 3.92s** |
| 100-server config parse + static audit (`--no-binary-check`) | **median 36.95 ms** (`p95 38.72 ms`) |

### Scan specific files (CI / pre-commit)
```bash
mcp-doctor scan .mcp.json .cursor/mcp.json --no-binary-check --format github
```

## Pre-commit Hook

```yaml
repos:
  - repo: https://github.com/anjalisrgi/mcp-doctor
    rev: v0.2.0
    hooks:
      - id: mcp-doctor
```

## GitHub Actions

```yaml
- uses: anjalisrgi/mcp-doctor@v0.2.0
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
