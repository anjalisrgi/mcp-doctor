"""mcp-doctor: Zero-dependency auditor and live probe for MCP server configs."""

from mcp_doctor.discovery import KNOWN_CONFIG_LAYOUTS, discover_config_files, load_config_file
from mcp_doctor.models import AuditReport, Finding, ProbeResult, ServerSpec
from mcp_doctor.probe import estimate_tokens, probe_stdio_server
from mcp_doctor.rules import audit_servers, audit_workspace, mask_secret

__all__ = [
    "AuditReport",
    "Finding",
    "KNOWN_CONFIG_LAYOUTS",
    "ProbeResult",
    "ServerSpec",
    "audit_servers",
    "audit_workspace",
    "discover_config_files",
    "estimate_tokens",
    "load_config_file",
    "mask_secret",
    "probe_stdio_server",
]

__version__ = "0.1.0"
