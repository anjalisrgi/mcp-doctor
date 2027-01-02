# Example MCP configurations

These examples are completely synthetic. They contain no real keys, tokens, or
machine paths from a real workstation. The flawed example uses made-up literal
values on purpose so `mcp-doctor` can flag and redact them.

## Clean example

`clean/.mcp.json` pins an exact package version, uses a relative path, and
references the token through an environment variable instead of a literal.

```bash
mcp-doctor check examples/clean --no-binary-check
```

Expected result: exit code `0` and `No issues found.`

## Flawed example

`flawed/.mcp.json` intentionally combines common preflight mistakes:

| Code | Problem in the example |
|---|---|
| `MCP003` | Literal token values in `env` and `headers` (shown as `[REDACTED]`) |
| `MCP004` | Unpinned `@latest` package run through `npx` |
| `MCP005` | Machine-specific `/Users/alice/project` path |
| `MCP006` | Plaintext `http://` URL for a non-localhost server |

```bash
mcp-doctor check examples/flawed --no-binary-check
```

Expected result: exit code `1`, with `MCP003`, `MCP004`, `MCP005`, and
`MCP006` findings. The literal synthetic values are never printed; the report
shows `[REDACTED]` instead.

## Preflight check in CI

Run the same static check in CI before any MCP server is started. Keep
`--no-binary-check` for untrusted pull request configs, and do not add
`--probe` there, because probing launches the configured command.

```yaml
- name: Audit MCP configs
  run: |
    pip install mcp-probe-doctor
    mcp-doctor check . --no-binary-check --strict
```

`--strict` also fails the job on warnings, not only on errors. Point `check`
at the directory that contains your real client config, for example
`mcp-doctor check examples/clean --no-binary-check` for the clean sample
above.
