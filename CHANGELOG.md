# Changelog

All notable changes to `mcp-doctor` are documented in this file.

## [Unreleased]

## [0.2.0] - 2026-12-22

### Added
- Staged MCP stdio lifecycle in `probe_stdio_server`: awaits and validates `initialize` response and negotiated `protocolVersion` before sending `notifications/initialized` and `tools/list`.
- Cursor-based `tools/list` pagination (`nextCursor`) with duplicate-cursor and max-page guards, plus `protocol_version` on `ProbeResult`.
- Recorded stdio handshake round-trip `latency_ms` in `ProbeResult` and JSON probe reports.
- Expanded CI test matrix (`ubuntu-latest`, `windows-latest`, Python `3.10`–`3.13`) on `actions/checkout@v7` and `actions/setup-python@v7`, plus manual `macos-check.yml` workflow.
- Comprehensive probe lifecycle, protocol-version, pagination, child-process cleanup, and static-audit safety tests (`19` unit tests).
- Added MCP compatibility matrix, safe untrusted-config execution guidance, sample JSON report docs, `SECURITY.md`, and `.github/PULL_REQUEST_TEMPLATE.md`.

### Fixed
- Failed or missing `tools/list` responses on tool-advertising servers now explicitly fail the probe (`ok=False` + `MCP008` error) instead of reporting `0` tools as passing.
- Child processes launched by `--probe` are deterministically terminated and reaped on timeout or handshake failure.

## [0.1.0] - 2026-12-17

### Added
- Zero-dependency MCP server config auditor (`MCP001`–`MCP008`), secret masking, client discovery, opt-in stdio `--probe`, token budgeting, pre-commit hook, and composite GitHub Action.
