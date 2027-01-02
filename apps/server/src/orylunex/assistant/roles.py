"""The tools an agent is offered: every one to a PM; to a teammate those that read and those that write on its work.
Each call is still checked against the role where it acts (assistant/access/membership.py)."""

from typing import Any

from orylunex.assistant.access.binding import Access
from orylunex.assistant.access.membership import Membership, for_a_teammate
from orylunex.assistant.files import Files
from orylunex.assistant.plans import Plans
from orylunex.assistant.proposals import Proposals
from orylunex.assistant.reads import Reads
from orylunex.assistant.ready import Ready
from orylunex.assistant.roster import Roster
from orylunex.assistant.running import Running
from orylunex.assistant.team import Team
from orylunex.assistant.toolbox import Tool
from orylunex.assistant.wake import Wake
from orylunex.assistant.wiki import Wiki
from orylunex.assistant.writes import Writes


def tools_for(access: Access, membership: Membership) -> list[Tool[Any]]:
    """To an agent that is in no project: what reads, and answers that there is nothing."""
    files, team = Files(access), Team(access)
    tools = Reads(access).tools() + Plans(access).tools() + team.reading_tools() + Wake(access).tools()
    tools += Proposals(access).tools() + Wiki(access).tools()
    tools += files.reading_tools() + Ready(access).tools() + Running(access).tools()
    if membership.roles:
        tools += (
            Wiki(access).writing_tools()
            + Writes(access).tools()
            + Roster(access).tools()
            + team.writing_tools()
            + files.writing_tools()
        )
    if not membership.leads():
        tools = [t for t in tools if t.internal or for_a_teammate(t.name, t.writes)]
    return tools
