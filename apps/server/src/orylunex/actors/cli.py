"""`orylunex actor`: an admin adds the agents that lead projects, says which, and gives each its token.
Settings → Agents in the web app does the same."""

import argparse
import json
from pathlib import Path

from orylunex.actors.connection import connection_settings
from orylunex.actors.models import Actor, ActorKind, Role
from orylunex.actors.service import ActorService
from orylunex.core.errors import InvalidError
from orylunex.core.text import in_columns


def _project(text: str) -> int:
    """The id of a project; `3:pm`, as roles were once given, is still that of 3."""
    number, _, role = text.partition(":")
    if role not in ("", Role.PM.value) or (":" in text and not role):
        raise argparse.ArgumentTypeError(f"give the project's id only, e.g. {number or 3}: its PM makes the others")
    try:
        return int(number)
    except ValueError:
        raise argparse.ArgumentTypeError(f"{text!r} is not the id of a project") from None


def add_actor_commands(sub: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    actor = sub.add_parser("actor", help="Add the AI agents that lead your projects, and give each its token")
    commands = actor.add_subparsers(dest="actor_command", required=True)
    in_help = (
        "Make it the PM of a project, by its id (repeat for more). A project has one PM, which makes its teammates"
        " itself; its token opens these projects only"
    )

    add = commands.add_parser("add", help="Add an agent: prints its id and its token, shown this once")
    add.add_argument("name", help="Its name, e.g. lead-bot: one word, shown in the history and as @lead-bot")
    add.add_argument(
        "--in", dest="projects", action="append", type=_project, default=[], metavar="PROJECT", help=in_help
    )

    commands.add_parser("list", help="The agents: id, name, the projects they are members of, and whether disabled")

    change = commands.add_parser("set", help="Change the projects an agent is the PM of")
    change.add_argument("id", help="The agent's id, e.g. act_7f3k9q2x")
    change.add_argument(
        "--in", dest="projects", action="append", type=_project, default=[], metavar="PROJECT", help=in_help
    )
    change.add_argument(
        "--out", action="append", type=int, default=[], metavar="PROJECT", help="Remove it from a project"
    )

    token = commands.add_parser("token", help="Give an agent a new token: the one before stops working at once")
    token.add_argument("id", help="The agent's id")

    for name, text in [
        ("disable", "Stop an agent from connecting: it stays in the history and on its tasks"),
        ("enable", "Let a disabled agent connect again"),
        ("remove", "Remove an agent that did nothing (one that did must be disabled)"),
    ]:
        commands.add_parser(name, help=text).add_argument("id", help="The agent's id")


def run_actor_command(args: argparse.Namespace, actors: ActorService, mcp_url: str | None = None) -> None:
    """Runs one `orylunex actor` command; InvalidError, ConflictError or NotFoundError says why it was refused.
    `mcp_url`: where `orylunex mcp --transport http` is reached (ORYLUNEX_MCP_URL), to print its settings too."""
    command = args.actor_command
    if command == "add":
        _check_projects(args.projects)
        added = actors.add_agent(args.name, _roles(args.projects))
        print(f"Added {describe(added.actor)}.")
        _print_connection(args.db, added.actor, added.token, mcp_url)
    elif command == "list":
        agents = [a for a in actors.list() if a.kind == ActorKind.AGENT]
        if not agents:
            print("No agent yet. Add one: orylunex actor add lead-bot --in 1")
        else:
            rows = [
                (str(a.public_id), a.name, ", ".join(_places(a)), "disabled" if a.disabled_at else "") for a in agents
            ]
            print(in_columns(rows))
    elif command == "set":
        if not args.projects and not args.out:
            raise InvalidError("Say what to change: --in or --out")
        agent = actors.agent(args.id)
        _check_projects(args.projects)
        for project in args.out:
            if project not in agent.projects:
                raise InvalidError(f"{agent.name} is not a member of project {project}")
        projects = {p: r for p, r in agent.projects.items() if p not in args.out} | _roles(args.projects)
        # On the memberships just read: a change made meanwhile is not undone by this one.
        changed = actors.set_access(args.id, projects=projects, expected_version=agent.version)
        print(f"Changed: {describe(changed)}.")
    elif command == "token":
        token = actors.new_token(args.id)
        agent = actors.agent(args.id)
        print(f"New token for {agent.name}: the one before no longer works.")
        _print_connection(args.db, agent, token, mcp_url)
    elif command in ("disable", "enable"):
        print(f"{describe(actors.set_disabled(args.id, command == 'disable'))}.")
    elif command == "remove":
        print(f"Removed {actors.remove(args.id).name}.")


def _check_projects(projects: list[int]) -> None:
    """A project given twice with --in is refused, as the API refuses it."""
    if len(set(projects)) < len(projects):
        raise InvalidError("A project is given twice with --in")


def _roles(projects: list[int]) -> dict[int, str]:
    return dict.fromkeys(projects, Role.PM.value)


def describe(agent: Actor) -> str:
    """ "lead-bot (pm in project 1, pm in project 3)", "qa-bot (teammate, qa, in project 2, disabled)"."""
    parts = _places(agent)
    if agent.disabled_at is not None:
        parts.append("disabled")
    return f"{agent.name} ({', '.join(parts)})"


def _places(agent: Actor) -> list[str]:
    """The role in each project."""
    parts = [
        f"{role}, {agent.specialties[project]}, in project {project}"
        if project in agent.specialties
        else f"{role} in project {project}"
        for project, role in sorted(agent.projects.items())
    ]
    return parts or ["in no project"]


def _print_connection(db: Path, agent: Actor, token: str, mcp_url: str | None) -> None:
    """The id, the token (shown this once: only its digest is kept), and the settings of an MCP client: over stdio,
    then over HTTP when its URL is known."""
    settings = connection_settings(db, agent, token, mcp_url)
    print(in_columns([("Id", str(agent.public_id)), ("Token", token)]))
    print("The token is shown this once. Put it in the agent's MCP settings, e.g.:")
    print(json.dumps({"mcpServers": {"orylunex": settings["stdio"]}}, indent=2))
    if settings["http"]:
        print("Or, for an agent that reaches the MCP server over HTTP:")
        print(json.dumps({"mcpServers": {"orylunex": settings["http"]}}, indent=2))
