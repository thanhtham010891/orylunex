"""The services of the other features, built for one agent (its changes are recorded as its own): `cli.py` makes them.
Tools never hold them: they reach the data through `assistant.access` (MemberView, MemberWrites), which limits every
read and write to the agent's projects."""

from dataclasses import dataclass

from orylunex.actors.callers import CallerService
from orylunex.actors.roster import RosterService
from orylunex.actors.service import ActorService
from orylunex.attachments.service import AttachmentService
from orylunex.comments.service import CommentService
from orylunex.core.clock import Clock
from orylunex.dependencies.service import DependencyService
from orylunex.mentions.service import MentionService
from orylunex.ordering.service import OrderService
from orylunex.projects.service import ProjectService
from orylunex.proposals.service import ProposalService
from orylunex.proposals.work import WorkService
from orylunex.questions.service import QuestionService
from orylunex.reports.service import ReportService
from orylunex.settings.service import SettingsService
from orylunex.tasks.queries import TaskQueries
from orylunex.tasks.service import TaskService
from orylunex.tasks.whose import WhoseRepository
from orylunex.team.queries import TeamQueries
from orylunex.timeline.queries import TimelineQueries
from orylunex.timeline.shift import ShiftService
from orylunex.wiki.service import WikiService


@dataclass(frozen=True)
class Features:
    actors: ActorService
    callers: CallerService
    roster: RosterService
    attachments: AttachmentService
    tasks: TaskService
    queries: TaskQueries
    projects: ProjectService
    ordering: OrderService
    dependencies: DependencyService
    mentions: MentionService
    comments: CommentService
    questions: QuestionService
    proposals: ProposalService
    work: WorkService
    reports: ReportService
    timeline: TimelineQueries
    shift: ShiftService
    settings: SettingsService
    team: TeamQueries
    whose: WhoseRepository
    wiki: WikiService
    clock: Clock
