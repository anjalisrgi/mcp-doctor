---
name: Good first issue / enhancement
about: Propose a new MCP client config target, lint rule, or probe improvement
title: ""
labels: ["good first issue", "enhancement"]
---

## Goal

Describe the MCP client config, diagnostic rule, or probe feature to add.

## Acceptance criteria

- Implementation added with zero external runtime dependencies (Python 3.10+ stdlib only)
- Unit tests added in `tests/` passing under `python -X warn_default_encoding -W error::EncodingWarning -m unittest discover -s tests -v`
- README updated if user-facing CLI options changed
