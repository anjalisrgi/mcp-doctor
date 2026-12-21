# Changelog

All notable changes to `mcp-doctor` are documented in this file.

## [Unreleased]

### Added
- Recorded stdio handshake round-trip `latency_ms` in `ProbeResult` and JSON probe reports.
- Expanded CI test matrix to `ubuntu-latest`, `windows-latest`, and `macos-latest`.
- Added unit tests for `--probe` handshake timeouts and malformed JSON-RPC responses.
- Added MCP compatibility matrix, safe untrusted-config execution guidance, and sample JSON report docs.
- Added `SECURITY.md` and `.github/PULL_REQUEST_TEMPLATE.md`.

## [0.1.0] - 2026-12-17

### Added
- Zero-dependency MCP server config auditor (`MCP001`–`MCP008`), secret masking, client discovery, opt-in stdio `--probe`, token budgeting, pre-commit hook, and composite GitHub Action.
