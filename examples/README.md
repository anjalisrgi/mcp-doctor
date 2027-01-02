# mcp-doctor Examples

These synthetic MCP client configs demonstrate clean vs flagged preflight scans without any real credentials or external network calls.

## 1. Clean pinned config (exit code `0`)

```sh
mcp-doctor check examples/clean --no-binary-check
```

- Uses `${API_KEY}` environment interpolation instead of a hardcoded token.
- Uses no unpinned `@latest` package tag.
- Expected exit code: `0`.

## 2. Flagged config with unpinned tag & placeholder token (exit code `1`)

```sh
mcp-doctor check examples/flagged --no-binary-check --strict --format markdown
```

- Flags the unpinned `@latest` package spec (`MCP004`).
- Keeps synthetic placeholder tokens redacted in output.
- Expected exit code with `--strict`: `1` (`0` without `--strict` because `MCP004` is a warning).
