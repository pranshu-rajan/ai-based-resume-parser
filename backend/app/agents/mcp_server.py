"""Standalone MCP server entrypoint supporting stdio and streamable-http transports."""
from __future__ import annotations

import argparse
from app.agents.mcp_tools import talentintel_mcp
from app.config import settings


def main() -> None:
    parser = argparse.ArgumentParser(description="Run TalentIntel MCP Server")
    parser.add_argument(
        "--transport",
        choices=["stdio", "streamable-http"],
        default=settings.MCP_TRANSPORT,
        help="MCP transport protocol (default from MCP_TRANSPORT env var)",
    )
    args = parser.parse_args()
    talentintel_mcp.run(transport=args.transport)


if __name__ == "__main__":
    main()
