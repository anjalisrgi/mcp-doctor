"""Unit tests for mcp_doctor.discovery."""

import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from mcp_doctor.discovery import discover_config_files, load_config_file


class TestDiscovery(unittest.TestCase):
    def test_discovers_and_normalizes_multiple_clients(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / ".mcp.json").write_text(
                json.dumps({"mcpServers": {"repo": {"command": "python", "args": ["-m", "srv"]}}}),
                encoding="utf-8",
            )
            (root / ".vscode").mkdir()
            (root / ".vscode" / "mcp.json").write_text(
                json.dumps({"servers": {"docs": {"type": "stdio", "command": "npx", "args": ["-y", "pkg@1.0.0"]}}}),
                encoding="utf-8",
            )
            (root / ".roo").mkdir()
            (root / ".roo" / "mcp.json").write_text(
                json.dumps({"mcpServers": {"roo-srv": {"command": "uvx", "args": ["srv@0.2.0"]}}}),
                encoding="utf-8",
            )
            (root / "opencode.json").write_text(
                json.dumps({"mcp": {"open": {"type": "local", "command": ["uvx", "open-mcp==1.0"]}}}),
                encoding="utf-8",
            )
            (root / ".codex").mkdir()
            (root / ".codex" / "config.toml").write_text(
                '[mcp_servers.codex]\ncommand = "python"\nargs = ["-m", "demo"]\n',
                encoding="utf-8",
            )

            discovered = discover_config_files(root)
            self.assertEqual(len(discovered), 5)

            specs_by_client = {}
            for path in discovered:
                specs, findings = load_config_file(path, root=root)
                self.assertEqual(findings, [], f"unexpected findings for {path}: {findings}")
                self.assertEqual(len(specs), 1)
                specs_by_client[specs[0].client] = specs[0]

            self.assertEqual(specs_by_client["opencode"].command, "uvx")
            self.assertEqual(specs_by_client["opencode"].args, ("open-mcp==1.0",))
            self.assertEqual(specs_by_client["codex-cli"].command, "python")
            self.assertEqual(specs_by_client["roo"].name, "roo-srv")

    def test_flags_wrong_top_level_key_and_invalid_json(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / ".vscode").mkdir()
            vscode = root / ".vscode" / "mcp.json"
            vscode.write_text(
                json.dumps({"mcpServers": {"bad": {"command": "python"}}}),
                encoding="utf-8",
            )
            specs, findings = load_config_file(vscode, root=root)
            self.assertEqual(len(specs), 1)
            self.assertEqual(len(findings), 1)
            self.assertEqual(findings[0].code, "MCP002")
            self.assertIn("servers", findings[0].message)

            broken = root / ".mcp.json"
            broken.write_text("{not-valid-json", encoding="utf-8")
            _, err_findings = load_config_file(broken, root=root)
            self.assertEqual(err_findings[0].code, "MCP001")
            self.assertEqual(err_findings[0].severity, "error")


if __name__ == "__main__":
    unittest.main()
