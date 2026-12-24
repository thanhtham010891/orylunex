"""Builds the service of every feature and connects them; features never construct each other."""

from dataclasses import dataclass
from pathlib import Path

from orylunex.accounts.models import DEFAULT_COST, PasswordCost
from orylunex.accounts.repository import AccountRepository
from orylunex.accounts.service import AccountService
from orylunex.actors.repository import ActorRepository
from orylunex.actors.service import ActorService
from orylunex.attachments.repository import AttachmentRepository
from orylunex.attachments.service import AttachmentService
from orylunex.attachments.storage import FileStore
from orylunex.comments.repository import AgentMentionRepository
from orylunex.comments.service import CommentService
from orylunex.core.acting import acting
from orylunex.core.clock import Clock, OrgTime, utcnow
from orylunex.core.db import Database
from orylunex.core.scheduler import Job, Scheduler
from orylunex.dependencies.repository import DependencyRepository
from orylunex.dependencies.service import DependencyService
from orylunex.history.models import EventActor, Via
from orylunex.history.repository import EventRepository
from orylunex.launch.service import LaunchService
from orylunex.mentions.repository import MentionRepository
from orylunex.mentions.service import MentionService
from orylunex.ordering.repository import OrderRepository
from orylunex.ordering.service import OrderService
from orylunex.projects.repository import ProjectRepository
from orylunex.projects.service import ProjectService
from orylunex.projects.statuses import clean_default_statuses
from orylunex.questions.repository import QuestionRepository
from orylunex.questions.service import QuestionService
from orylunex.reports.repository import ReportRepository
from orylunex.reports.service import ReportService
from orylunex.schedules.queries import ScheduleQueries
from orylunex.schedules.repository import ScheduleRepository
from orylunex.schedules.service import ScheduleService
from orylunex.settings.repository import SettingsRepository
from orylunex.settings.service import SettingsService
from orylunex.tasks.bulk import BulkTaskService
from orylunex.tasks.queries import TaskQueries
from orylunex.tasks.repository import TaskRepository
from orylunex.tasks.service import TaskService
from orylunex.team.queries import TeamQueries
from orylunex.team.ready import ReadyRepository
from orylunex.team.repository import PresenceRepository, TeamRepository
from orylunex.team.sessions import SessionRepository
from orylunex.timeline.queries import TimelineQueries
from orylunex.timeline.repository import BaselineRepository, FollowerRepository, PlanRepository
from orylunex.timeline.service import TimelineService
from orylunex.timeline.shift import ShiftService


@dataclass(frozen=True)
class Services:
    actors: ActorService
    tasks: TaskService
    bulk_tasks: BulkTaskService
    task_queries: TaskQueries
    projects: ProjectService
    schedules: ScheduleService
    schedule_queries: ScheduleQueries
    ordering: OrderService
    dependencies: DependencyService
    attachments: AttachmentService
    comments: CommentService
    questions: QuestionService
    reports: ReportService
    mentions: MentionService
    timeline: TimelineService
    timeline_queries: TimelineQueries
    shift: ShiftService
    settings: SettingsService
    accounts: AccountService
    team: TeamQueries
    launch: LaunchService
    clock: Clock


def build_services(
    db: Database,
    files_dir: Path | str,
    clock: Clock = utcnow,
    via: Via | None = None,
    actor: EventActor | None = None,
    max_files_bytes: int | None = None,
    password_cost: PasswordCost = DEFAULT_COST,
) -> Services:
    """All services over one database. `files_dir` stores attachment files (created on first upload), at most
    `max_files_bytes` of them in all (None: no limit). `via` marks the history entries of every change made through
    these services, and `actor` names who made them; with neither, each is marked with whoever is acting
    (core/acting.py). `password_cost`: what a password check costs (tests lower it)."""
    tasks_repo, projects_repo, events = TaskRepository(db), ProjectRepository(db), EventRepository(db, via, actor)
    actors_repo = ActorRepository(db)
    dependencies_repo = DependencyRepository(db)
    # Tasks and schedules read the org's time zone and trash retention through these, not by importing settings.
    settings = SettingsService(SettingsRepository(db), events, clock=clock, clean_statuses=clean_default_statuses)
    org_time = OrgTime(clock, settings.timezone)
    dependencies = DependencyService(dependencies_repo, tasks_repo, events, clock=clock)
    schedules_repo = ScheduleRepository(db)
    plans, baselines = PlanRepository(db), BaselineRepository(db)

    def week_start() -> int:
        return settings.get().week_start

    actors = ActorService(actors_repo, clock=clock, project_exists=lambda i: projects_repo.get(i) is not None)
    projects = ProjectService(projects_repo, events, clock=clock)

    schedule_queries = ScheduleQueries(
        schedules_repo,
        events,
        org_time=org_time,
        trash_retention_days=settings.trash_retention_days,
        week_start=week_start,
    )
    schedules = ScheduleService(
        schedules_repo,
        tasks_repo,
        projects_repo,
        events,
        schedule_queries,
        org_time=org_time,
        trash_retention_days=settings.trash_retention_days,
        week_start=week_start,
    )
    settings.week_start_hooks.append(schedules.on_week_start_changed)
    tasks = TaskService(
        tasks_repo,
        projects_repo,
        events,
        actors_repo,
        org_time=org_time,
        trash_retention_days=settings.trash_retention_days,
        completion_guards=[dependencies.check_not_blocked],
        completion_hooks=[schedules.on_run_closed],
        trash_emptiers=[schedules.empty_trash],
    )
    return Services(
        actors=actors,
        tasks=tasks,
        bulk_tasks=BulkTaskService(tasks_repo, tasks),
        task_queries=TaskQueries(
            tasks_repo,
            events,
            org_time=org_time,
            trash_retention_days=settings.trash_retention_days,
        ),
        projects=projects,
        schedules=schedules,
        schedule_queries=schedule_queries,
        ordering=OrderService(OrderRepository(db), tasks_repo, tasks),
        dependencies=dependencies,
        attachments=AttachmentService(
            AttachmentRepository(db),
            FileStore(files_dir),
            tasks_repo,
            events,
            clock=clock,
            max_total_bytes=max_files_bytes,
        ),
        comments=CommentService(tasks_repo, events, AgentMentionRepository(db), clock=clock),
        questions=QuestionService(QuestionRepository(db), tasks_repo, events, clock=clock),
        reports=ReportService(
            ReportRepository(db),
            events,
            project_exists=lambda i: projects_repo.get(i) is not None,
            org_time=org_time,
        ),
        mentions=MentionService(MentionRepository(db), tasks_repo),
        timeline=TimelineService(plans, baselines, clock=clock),
        timeline_queries=TimelineQueries(
            plans,
            dependencies_repo,
            working_days=settings.working_days,
            holidays=settings.holiday_dates,
            baselines=baselines,
            org_time=org_time,
        ),
        shift=ShiftService(tasks_repo, FollowerRepository(db), tasks, settings.working_days, settings.holiday_dates),
        settings=settings,
        accounts=AccountService(AccountRepository(db), actors_repo, clock=clock, cost=password_cost),
        team=TeamQueries(
            TeamRepository(db),
            events,
            actors_repo,
            org_time=org_time,
            presence=PresenceRepository(db),
            ready=ReadyRepository(db),
            sessions=SessionRepository(db),
        ),
        launch=LaunchService(actors, projects, projects_repo.atomic, clock=clock),
        clock=clock,
    )


def register_jobs(scheduler: Scheduler, services: Services) -> None:
    """The background jobs of the features, in the order of each pass. Requests never purge: the
    trash lists leave expired items out until the trash job runs."""

    def expired_trash() -> None:
        """Delete for good what has been in the trash longer than the retention, then the files nobody refers to
        any more (after the transactions). The files go even when a purge fails: its batches before the failure
        are committed, and their files deleted with them."""
        try:
            services.tasks.purge_expired()
            services.schedules.purge_expired()
        finally:
            services.attachments.remove_deleted()

    # Files of a deletion that the app was stopped in the middle of.
    scheduler.add("deleted files", _by_scheduler(services.attachments.remove_deleted), at_start_only=True)
    scheduler.add("schedule runs", _by_scheduler(services.schedules.run_due))
    scheduler.add("resume dates", _by_scheduler(services.tasks.resume_due))
    scheduler.add("expired trash", _by_scheduler(expired_trash))
    scheduler.add("expired sessions", _by_scheduler(services.accounts.purge_expired))


def _by_scheduler(job: Job) -> Job:
    """The job, its changes recorded as the scheduler's."""

    def run() -> object:
        with acting(via="scheduler"):
            return job()

    return run
