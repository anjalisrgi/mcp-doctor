# mcp-doctor

[![CI](https://github.com/anjalisrgi/mcp-doctor/actions/workflows/ci.yml/badge.svg)](https://github.com/anjalisrgi/mcp-doctor/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)

A **zero-dependency** Python auditor, security linter, and live handshake/token-budget probe for **Model Context Protocol (MCP)** configurations across AI coding tools.

## Why `mcp-doctor`?

Teams commit `.mcp.json`, `.cursor/mcp.json`, `.vscode/mcp.json`, `.roo/mcp.json`, `.codex/config.toml`, and `opencode.json` files every day — and the same 5 bugs repeatedly break teammates and CI:
1. **Hardcoded API keys** pasted straight into `"env"` or HTTP `"headers"`.
2. **Unpinned `@latest` / unversioned packages** executed automatically via `npx` or `uvx`.
3. **Non-portable local paths** (`/Users/alice/...`, `C:\Users\bob\...`) committed to shared repo configs.
4. **Client schema mismatches** (for example using `"mcpServers"` inside `.vscode/mcp.json`, which expects `"servers"`, or inside `opencode.json`, which expects `"mcp"`).
5. **Silent handshake failures & tool token bloat** — stdio servers printing logs to `stdout` (corrupting JSON-RPC) or exposing 60+ huge tool definitions that consume thousands of context tokens before the first prompt.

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
| `MCP008` | error/warning | Opt-in `--probe`: stdout JSON-RPC framing noise, failed `initialize`, missing tool descriptions, or token budget overrun |

## Installation

Install directly from the `v0.1.0` GitHub Release:

```bash
pip install git+https://github.com/anjalisrgi/mcp-doctor.git@v0.1.0
```

Or run without installing globally via `uvx`:

```bash
uvx --from git+https://github.com/anjalisrgi/mcp-doctor.git@v0.1.0 mcp-doctor --help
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

Example output:
```text
Checked 2 config file(s), 2 server(s).
Probe [repo-tools]: OK (12 tools, ~940 tokens)
[WARNING] .mcp.json:4 [repo-tools] MCP004: Server 'repo-tools' runs unpinned package 'acme-mcp@latest' via 'npx'; pin an exact version to prevent supply-chain drift.
```

### Scan specific files (CI / pre-commit)
```bash
mcp-doctor scan .mcp.json .cursor/mcp.json --no-binary-check --format github
```

## Pre-commit Hook

```yaml
repos:
  - repo: https://github.com/anjalisrgi/mcp-doctor
    rev: v0.1.0
    hooks:
      - id: mcp-doctor
```

## GitHub Actions

```yaml
- uses: anjalisrgi/mcp-doctor@v0.1.0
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
