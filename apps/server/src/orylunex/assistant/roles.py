"""The tools an agent is offered, by its roles in its projects: a viewer only reads, a
developer or a tester does not reshape the plan. Each call is still checked against the role where it acts
(assistant/access/membership.py)."""

from typing import Any

from orylunex.assistant.access.binding import Access
from orylunex.assistant.access.membership import PM_ONLY, TEAMMATE_WRITES, Membership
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
from orylunex.assistant.writes import Writes


def tools_for(access: Access, membership: Membership) -> list[Tool[Any]]:
    """Every reading tool; the writing tools when a role of the agent writes somewhere; those that reshape a plan or
    the team and the PM's own tools when it is a project manager somewhere."""
    files, team = Files(access), Team(access)
    tools = Reads(access).tools() + Plans(access).tools() + team.reading_tools() + Wake(access).tools()
    tools += Proposals(access).tools()
    tools += files.reading_tools() + Ready(access).tools() + Running(access).tools()
    if membership.writes_anywhere():
        tools += Writes(access).tools() + Roster(access).tools() + team.writing_tools() + files.writing_tools()
    if membership.only_a_teammate():
        tools = [t for t in tools if not t.writes or t.internal or t.name in TEAMMATE_WRITES]
    if not membership.plans_anywhere():
        tools = [t for t in tools if t.name not in PM_ONLY]
    return tools
