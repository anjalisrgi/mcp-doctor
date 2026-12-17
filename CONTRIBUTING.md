# Contributing to mcp-doctor

Contributions are welcome — especially new MCP client config layouts, lint rules (`MCP009+`), and regression tests.

## Local Setup

Requires **Python 3.10+** (zero external runtime dependencies):

```bash
pip install -e .
python -X warn_default_encoding -W error::EncodingWarning -m unittest discover -s tests -v
```

## Ideas for First Contributions

- Add support for additional MCP clients in `src/mcp_doctor/discovery.py` (`KNOWN_CONFIG_LAYOUTS`).
- Add new static checks in `src/mcp_doctor/rules.py` (with unit tests using synthetic non-secret tokens).
- Add SARIF output formatting or HTTP/SSE live probe support.

## License

By contributing, you agree that your contributions are licensed under the [MIT License](LICENSE).
