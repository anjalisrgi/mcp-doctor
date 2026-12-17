"""Unit tests for mcp_doctor.rules."""

from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from mcp_doctor.models import ServerSpec
from mcp_doctor.rules import audit_servers


def _synth(*parts: str) -> str:
    """Assemble synthetic credentials without embedding raw token patterns."""
    return "".join(parts)


class TestRules(unittest.TestCase):
    def test_detects_masked_secrets_in_env_headers_and_args(self) -> None:
        fake_ant = _synth("sk-", "ant-", "api03-", "AbCdEfGhIjKlMnOpQrStUvWxYz1234")
        fake_gh = _synth("gh", "p_", "1234567890abcdefGHIJ123456")

        servers = [
            ServerSpec(
                name="leak-env",
                client="claude-code",
                config_path=".mcp.json",
                command="python",
                env={"ANTHROPIC_API_KEY": fake_ant, "SAFE_REF": "${ANTHROPIC_API_KEY}"},
            ),
            ServerSpec(
                name="leak-http",
                client="cursor",
                config_path=".cursor/mcp.json",
                url="http://mcp.internal.example/sse",
                headers={"Authorization": f"Bearer {fake_gh}"},
            ),
        ]

        findings = audit_servers(servers, check_binaries=False)
        codes = {f.code for f in findings}
        self.assertIn("MCP003", codes)
        self.assertIn("MCP006", codes)
        for item in findings:
            self.assertNotIn(fake_ant, item.message)
            self.assertNotIn(fake_gh, item.message)

    def test_detects_unpinned_npx_and_home_paths_and_missing_binary(self) -> None:
        servers = [
            ServerSpec(
                name="unpinned",
                client="cursor",
                config_path=".cursor/mcp.json",
                command="npx",
                args=("-y", "@acme/mcp-server@latest"),
            ),
            ServerSpec(
                name="local-only",
                client="claude-code",
                config_path=".mcp.json",
                command="/Users/alice/venvs/tool/bin/python",
                args=("-m", "srv"),
            ),
            ServerSpec(
                name="pinned-clean",
                client="claude-code",
                config_path=".mcp.json",
                command="python",
                args=("-m", "srv"),
                env={"API_KEY": "${API_KEY}"},
            ),
        ]

        findings = audit_servers(servers, check_binaries=True)
        by_server: dict[str, set[str]] = {}
        for f in findings:
            if f.server:
                by_server.setdefault(f.server, set()).add(f.code)

        self.assertIn("MCP004", by_server["unpinned"])
        self.assertIn("MCP005", by_server["local-only"])
        self.assertIn("MCP007", by_server["local-only"])
        self.assertNotIn("pinned-clean", by_server)


if __name__ == "__main__":
    unittest.main()
