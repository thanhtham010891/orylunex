"""What the code of one version of Orylunex says of itself, as JSON: its commands, and the tools an agent is offered.
`build.mjs` runs it in the environment of that version, so it uses only what every version has: the parser of the
command line, and `orylunex mcp` as an agent's client starts it, on a database of its own."""

import argparse
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

from orylunex.cli import build_parser


def command(parser: argparse.ArgumentParser, name: str, about: str = "") -> dict:
    formatter = parser._get_formatter()
    options, commands = [], []
    for action in parser._actions:
        if isinstance(action, argparse._SubParsersAction):
            abouts = {choice.dest: choice.help or "" for choice in action._choices_actions}
            commands = [command(sub, f"{name} {key}", abouts.get(key, "")) for key, sub in action.choices.items()]
        elif action.help != argparse.SUPPRESS and not isinstance(action, argparse._HelpAction):
            value = formatter._format_args(action, formatter._get_default_metavar_for_optional(action))
            names = [f"{option} {value}".strip() for option in action.option_strings] or [str(action.metavar or action.dest)]
            options.append({"names": names, "help": formatter._expand_help(action) if action.help else ""})
    usage = " ".join(parser.format_usage().removeprefix("usage: ").split())
    return {
        "name": name,
        "about": about or parser.description or "",
        "usage": usage,
        "options": options,
        "commands": commands,
    }


def orylunex(database: Path, *args: str) -> list[str]:
    return [sys.executable, "-c", "from orylunex.cli import main; main()", "--db", str(database), *args]


def tools() -> list[dict]:
    """The tools of the agent that leads a project, asked for over MCP."""
    with tempfile.TemporaryDirectory() as folder:
        database = Path(folder) / "docs.db"
        sample = subprocess.run(orylunex(database, "sample"), capture_output=True, text=True)
        if sample.returncode:
            raise SystemExit(f"No sample data: {sample.stderr}")
        # From 0.2 on an agent is made the PM of a project; before, a member of it with a role.
        for project in ("1", "1:pm"):
            added = subprocess.run(orylunex(database, "actor", "add", "docs", "--in", project), capture_output=True, text=True)
            if added.returncode == 0:
                break
        else:
            raise SystemExit(f"No agent could be added: {added.stderr}")
        # Up to 0.2.2 a colon followed each name.
        said = dict(re.findall(r"^(Id|Token):?\s+(\S+)$", added.stdout, re.MULTILINE))
        hello = {
            "protocolVersion": "2025-06-18",
            "capabilities": {},
            "clientInfo": {"name": "website", "version": "1"},
        }
        with subprocess.Popen(
            orylunex(database, "mcp", "--as", said["Id"]),
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            text=True,
            env=os.environ | {"ORYLUNEX_TOKEN": said["Token"]},
        ) as server:
            assert server.stdin and server.stdout

            def send(**message: object) -> None:
                server.stdin.write(json.dumps({"jsonrpc": "2.0", **message}) + "\n")
                server.stdin.flush()

            def answer(number: int) -> dict:
                for line in server.stdout:
                    message = json.loads(line)
                    if message.get("id") == number:
                        return message["result"]
                raise SystemExit("orylunex mcp ended without an answer")

            send(id=1, method="initialize", params=hello)
            answer(1)
            send(method="notifications/initialized")
            send(id=2, method="tools/list", params={})
            found = answer(2)["tools"]
            server.stdin.close()
        return found


if __name__ == "__main__":
    json.dump({"command": command(build_parser(), "orylunex"), "tools": tools()}, sys.stdout)
