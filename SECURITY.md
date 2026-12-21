# Security Policy

## Reporting a Vulnerability

`mcp-doctor` audits AI MCP configurations that may contain credentials or local executable specs.

- Please report vulnerabilities or credential-masking bypasses privately via [GitHub Security Advisories](https://github.com/anjalisrgi/mcp-doctor/security/advisories/new) rather than posting live credentials or unredacted configs in public issues.
- Static checks (`mcp-doctor check` without `--probe`) never execute configured commands; use `--probe` only against trusted servers.
