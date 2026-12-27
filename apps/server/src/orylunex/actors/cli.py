"""`orylunex actor`: an admin adds the agents, invites them into projects with a role in each, and gives each its
token. Settings → Agents in the web app does the same."""

import argparse
import json
from pathlib import Path

from orylunex.actors.connection import connection_settings
from orylunex.actors.models import GIVEN_ROLES, MAX_SPECIALTY_LENGTH, ROLE_RULE, Actor, ActorKind
from orylunex.actors.service import ActorService
from orylunex.core.errors import InvalidError

ROLES = [r.value for r in GIVEN_ROLES]


def membership(text: str) -> tuple[int, str, str | None]:
    """ "3:developer" or "3:developer:frontend": a project's id, the agent's role in it, and its specialty there."""
    project, _, rest = text.partition(":")
    role, _, specialty = rest.partition(":")
    if not project.strip().isdigit() or role.strip().lower() not in ROLES:
        raise argparse.ArgumentTypeError(
            f"give PROJECT:ROLE or PROJECT:ROLE:SPECIALTY, e.g. 3:developer:frontend, the role {ROLE_RULE}"
        )
    if len(specialty.strip()) > MAX_SPECIALTY_LENGTH:
        raise argparse.ArgumentTypeError(f"a specialty is up to {MAX_SPECIALTY_LENGTH} characters")
    return int(project), role.strip().lower(), specialty.strip() or None


def add_actor_commands(sub: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    actor = sub.add_parser("actor", help="Add the AI agents, invite them into projects, and give each its token")
    commands = actor.add_subparsers(dest="actor_command", required=True)
    in_help = (
        f"Make it a member of a project, with a role there and, if you like, its specialty: PROJECT:ROLE[:SPECIALTY],"
        f" e.g. 3:tester or 3:developer:frontend, the role {ROLE_RULE} (repeat for more). It reaches these projects"
        " only"
    )

    add = commands.add_parser("add", help="Add an agent: prints its id and its token, shown this once")
    add.add_argument("name", help="Its name, e.g. dev-bot: one word, shown in the history and as @dev-bot")
    add.add_argument("--in", dest="projects", action="append", type=membership, default=[], help=in_help)

    commands.add_parser("list", help="The agents: id, name, the projects they are members of, and whether disabled")

    change = commands.add_parser("set", help="Change the projects an agent is a member of, or its role in one")
    change.add_argument("id", help="The agent's id, e.g. act_7f3k9q2x")
    change.add_argument("--in", dest="projects", action="append", type=membership, default=[], help=in_help)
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
        added = actors.add_agent(args.name, _roles(args.projects), _specialties(args.projects))
        print(f"Added {describe(added.actor)}.")
        _print_connection(args.db, added.actor, added.token, mcp_url)
    elif command == "list":
        agents = [a for a in actors.list() if a.kind == ActorKind.AGENT]
        if not agents:
            print("No agent yet. Add one: orylunex actor add dev-bot --in 1:developer")
        for agent in agents:
            print(f"{agent.public_id}  {describe(agent)}")
    elif command == "set":
        if not args.projects and not args.out:
            raise InvalidError("Say what to change: --in or --out")
        agent = actors.agent(args.id)
        _check_projects(args.projects)
        for project in args.out:
            if project not in agent.projects:
                raise InvalidError(f"{agent.name} is not a member of project {project}")
        given = {p for p, _, _ in args.projects}
        projects = {p: r for p, r in agent.projects.items() if p not in args.out} | _roles(args.projects)
        # A project given with --in takes its specialty from it (none if none is given); the others keep theirs.
        kept = {p: s for p, s in agent.specialties.items() if p in projects and p not in given}
        specialties = kept | _specialties(args.projects)
        # On the memberships just read: a change made meanwhile is not undone by this one.
        changed = actors.set_access(args.id, projects=projects, specialties=specialties, expected_version=agent.version)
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


def _check_projects(memberships: list[tuple[int, str, str | None]]) -> None:
    """A project given twice with --in is refused, as the API refuses it: which role was meant is unknown."""
    if len({project for project, _, _ in memberships}) < len(memberships):
        raise InvalidError("A project is given twice with --in")


def _roles(memberships: list[tuple[int, str, str | None]]) -> dict[int, str]:
    return {project: role for project, role, _ in memberships}


def _specialties(memberships: list[tuple[int, str, str | None]]) -> dict[int, str]:
    return {project: specialty for project, _, specialty in memberships if specialty}


def describe(agent: Actor) -> str:
    """ "dev-bot (developer in project 1, pm in project 3)", "qa-bot (tester, qa, in project 2, disabled)"."""
    parts = [
        f"{role}, {agent.specialties[project]}, in project {project}"
        if project in agent.specialties
        else f"{role} in project {project}"
        for project, role in sorted(agent.projects.items())
    ]
    if not parts:
        parts.append("in no project")
    if agent.disabled_at is not None:
        parts.append("disabled")
    return f"{agent.name} ({', '.join(parts)})"


def _print_connection(db: Path, agent: Actor, token: str, mcp_url: str | None) -> None:
    """The id, the token (shown this once: only its digest is kept), and the settings of an MCP client: over stdio,
    then over HTTP when its URL is known."""
    settings = connection_settings(db, agent, token, mcp_url)
    print(f"Id:    {agent.public_id}")
    print(f"Token: {token}")
    print("The token is shown this once. Put it in the agent's MCP settings, e.g.:")
    print(json.dumps({"mcpServers": {"orylunex": settings["stdio"]}}, indent=2))
    if settings["http"]:
        print("Or, for an agent that reaches orylunex mcp --transport http:")
        print(json.dumps({"mcpServers": {"orylunex": settings["http"]}}, indent=2))
