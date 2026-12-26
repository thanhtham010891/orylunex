"""What an MCP client needs to connect as an agent: over stdio, the command that starts `orylunex mcp`, its arguments
and the token; over HTTP, the URL and the headers. As `orylunex actor` prints them and Settings → Agents shows them."""

import shutil
from pathlib import Path
from typing import Any

from orylunex.actors.models import Actor

CREDENTIAL_VARIABLE = "ORYLUNEX_TOKEN"
"""Where `orylunex mcp` reads the agent's token: not an argument, which other users of the machine can see and the
shell keeps in its history."""


AGENT_HEADER = "X-Orylunex-Agent"


def connection_settings(db: Path, agent: Actor, token: str, mcp_url: str | None) -> dict[str, Any]:
    """The settings of the `orylunex` server of an MCP client, e.g. under "mcpServers": `stdio`, and `http` when
    `orylunex mcp --transport http` is reachable at `mcp_url` (ORYLUNEX_MCP_URL of the web server; None: no
    `http`)."""
    # The database by the path it was given: a link is not followed, as its attachments and config.toml are next to it.
    # The command found where this one ran from (its virtual environment's), whole: an MCP client starts it with a
    # PATH of its own.
    found = shutil.which("orylunex")
    stdio = {
        "command": str(Path(found).resolve()) if found else "orylunex",
        "args": ["--db", str(Path(db).absolute()), "mcp", "--as", agent.public_id or ""],
        "env": {CREDENTIAL_VARIABLE: token},
    }
    http = None
    if mcp_url:
        http = {
            "type": "http",
            "url": f"{mcp_url}/mcp",
            "headers": {AGENT_HEADER: agent.public_id or "", "Authorization": f"Bearer {token}"},
        }
    return {"stdio": stdio, "http": http}
