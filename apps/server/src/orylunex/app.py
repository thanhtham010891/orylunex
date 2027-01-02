"""The web app: builds the services, mounts the API routes of every feature and the UI, runs the scheduler and the
daily backup."""

import json
import sqlite3
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager, suppress
from importlib.metadata import version
from pathlib import Path
from typing import Any

import anyio
import anyio.to_thread
from fastapi import Depends, FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, Response

from orylunex import config
from orylunex.accounts import api as accounts_api
from orylunex.accounts.gate import SessionGate, admin_only, read_session_again, session_of, still_signed_in
from orylunex.accounts.models import DEFAULT_COST, PasswordCost
from orylunex.actors import api as actors_api
from orylunex.actors import roster_api
from orylunex.actors.models import Access, Actor, ActorKind, Team
from orylunex.agents import proposal_executor
from orylunex.attachments import api as attachments_api
from orylunex.attachments.storage import FileStore
from orylunex.backups import api as backups_api
from orylunex.backups.daily import DailyBackup
from orylunex.backups.folder import BackupFolder, folders_elsewhere
from orylunex.backups.service import BackupService
from orylunex.comments import api as comments_api
from orylunex.core.busy import is_busy
from orylunex.core.clock import Clock, utcnow
from orylunex.core.db import Database
from orylunex.core.errors import BusyError, DomainError
from orylunex.core.http import Guard, refused
from orylunex.core.live import LIVE, Live
from orylunex.core.middleware import (
    MAX_BODY_BYTES,
    BodyLimit,
    Compression,
    NewestEvent,
    SameOrigin,
    SecurityHeaders,
    SlowRequestLog,
)
from orylunex.core.scheduler import Scheduler
from orylunex.dependencies import api as dependencies_api
from orylunex.mentions import api as mentions_api
from orylunex.orbit import api as orbit_api
from orylunex.orbit import log_api as orbit_log_api
from orylunex.orbit import questions_api as orbit_questions_api
from orylunex.orbit import run_api as orbit_run_api
from orylunex.orbit.models import OrbitConfiguration
from orylunex.orbit.wire import AwayError, RefusedError, Wire, orbit_folder, socket_path
from orylunex.ordering import api as ordering_api
from orylunex.projects import api as projects_api
from orylunex.projects.models import Project
from orylunex.proposals import api as proposals_api
from orylunex.questions import api as questions_api
from orylunex.reports import api as reports_api
from orylunex.schedules import api as schedules_api
from orylunex.schedules.models import Schedule
from orylunex.schedules.serializer import ScheduleSerializer
from orylunex.schedules.serializer import task_fields as schedule_task_fields
from orylunex.services import build_services, register_jobs
from orylunex.settings import api as settings_api
from orylunex.settings.models import OrgSettings
from orylunex.speech import api as speech_api
from orylunex.speech.models import SpeechFolder
from orylunex.tasks import api as tasks_api
from orylunex.tasks import bulk_api
from orylunex.tasks.models import Task
from orylunex.tasks.serializer import TaskSerializer
from orylunex.team import api as team_api
from orylunex.timeline import api as timeline_api
from orylunex.web import OPEN_PAGES, STATIC_DIR, html_shell, mount_ui
from orylunex.wiki import api as wiki_api
from orylunex.wiki.models import Page

APP_NAME = "Orylunex"


def create_app(
    db_path: Path | str | None = None,
    static_dir: Path | None = None,
    files_dir: Path | str | None = None,
    clock: Clock | None = None,
    password_cost: PasswordCost = DEFAULT_COST,
) -> FastAPI:
    """Build the app. `static_dir` holds the built web UI (index.html + assets/), see apps/web/.
    `files_dir` stores attachment files (default: `attachments/` next to the database). `clock` is the time the
    services see (default: the real one; tests fix it, see tests/conftest.py). `password_cost` is what a password check
    costs (tests lower it: no setting does)."""
    static_dir = static_dir or STATIC_DIR
    server = config.load(db_path, files_dir)
    db = Database(server.db_path, read_connections=server.read_connections)
    services = build_services(
        db,
        server.files_dir,
        clock=clock or utcnow,
        max_files_bytes=server.max_files_bytes,
        size_limits=server.size_limits,
        password_cost=password_cost,
        executor=proposal_executor(db, server.files_dir, clock or utcnow),
    )
    data_folders = [str(Path(server.db_path).resolve().parent), str(Path(server.files_dir).resolve())]

    def private_folders() -> list[str]:
        """Where this server keeps its data, read again each time: no session of an agent may read there."""
        return [*data_folders, *folders_elsewhere(server.db_path)]

    backups = BackupService(
        BackupFolder(server.db_path, server.backups_folder, chosen=server.backups_elsewhere),
        FileStore(server.files_dir),
        services.settings.today,
        server.backups_kept,
    )
    serializer = TaskSerializer(
        services.task_queries,
        services.projects,
        services.actors,
        extra_fields=[
            dependencies_api.task_fields(services.dependencies),
            attachments_api.task_fields(services.attachments),
            schedule_task_fields(services.schedule_queries),
        ],
    )
    schedule_serializer = ScheduleSerializer(services.schedule_queries, services.projects, serializer)

    guarded = Guard(
        {
            Task: serializer.one,
            Page: lambda page: wiki_api.page_out(services.wiki, page),
            Schedule: schedule_serializer.one,
            Project: lambda project: projects_api.serialize_one(services.projects, project),
            Team: roster_api.team_out,
            OrbitConfiguration: lambda stored: orbit_api.configuration_out(stored, private_folders()),
            OrgSettings: lambda settings: settings_api.serialize_settings(settings, services.settings),
            Actor: lambda a: actors_api.agent_out(a) if a.kind == ActorKind.AGENT else accounts_api.person_out(a),
        }
    )

    def purge_files() -> None:
        """After a purge asked for by a request: the files of the attachments it deleted go at once."""
        services.attachments.remove_deleted()

    checks = accounts_api.PasswordChecks(server.trusted_proxy)
    scheduler = Scheduler(server.scheduler_interval)
    register_jobs(scheduler, services)
    live = Live(Path(server.db_path))

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[dict[str, Any]]:
        scheduler.start()  # runs, resumes and purges that came due while the app was stopped, then the loop
        daily = DailyBackup(backups) if server.backups_kept else None
        if daily:
            daily.start()
        async with anyio.create_task_group() as tasks:
            tasks.start_soon(live.run)
            yield {LIVE: live}
            tasks.cancel_scope.cancel()
        live.close()
        await scheduler.stop()
        if daily:
            await anyio.to_thread.run_sync(daily.stop)
        checks.close()
        db.close()

    app = FastAPI(title=APP_NAME, lifespan=lifespan, dependencies=[Depends(read_session_again)])
    app.state.db = db
    app.add_middleware(NewestEvent, newest=services.team.latest)
    app.add_middleware(
        BodyLimit,
        max_bytes=MAX_BODY_BYTES,
        upload_path=attachments_api.UPLOAD_PATH,
        upload_max_bytes=attachments_api.max_upload_bytes(server.size_limits),
    )
    app.add_middleware(Compression, skip=attachments_api.CONTENT_PATH)
    app.add_middleware(
        SessionGate, accounts=services.accounts, pages=OPEN_PAGES, not_found=lambda: html_shell(static_dir, 404)
    )
    app.add_middleware(SlowRequestLog, threshold_ms=server.slow_request_ms)
    app.add_middleware(SameOrigin, allowed_hosts=server.allowed_hosts)
    # Added last: it runs first, so the refusals of the others carry its headers.
    app.add_middleware(SecurityHeaders, https=server.secure_cookies)

    @app.exception_handler(DomainError)
    async def refusal(_request: Request, exc: DomainError) -> JSONResponse:
        return refused(exc)

    @app.exception_handler(RequestValidationError)
    async def invalid(_request: Request, exc: RequestValidationError) -> Response:
        """What is wrong, and where, as FastAPI says it, without the value that was sent: half a character pair or NaN
        cannot be written into an answer."""
        detail = [{key: error[key] for key in ("loc", "msg", "type")} for error in exc.errors()]
        return Response(json.dumps({"detail": detail}), 422, media_type="application/json")

    @app.exception_handler(sqlite3.OperationalError)
    async def busy(_request: Request, exc: sqlite3.OperationalError) -> JSONResponse:
        """A route that calls a service without the Guard answers busy as one with it does; any other error is a 500."""
        if not is_busy(exc):
            raise exc
        return refused(BusyError())

    admin = [Depends(admin_only)]
    wire = Wire(socket_path(), version("orylunex"), Path(server.db_path))

    def is_admin(request: Request) -> bool:
        return session_of(request).person.access == Access.ADMIN

    def tell_answered(project: int) -> None:
        """Best-effort: while nobody hears it, the answer waits in the database."""
        with suppress(AwayError, RefusedError):
            wire.ask("answered", within=3, project=project)

    for router in (
        # Before the routes of one task: /api/tasks/bulk/restore is not /api/tasks/{task_id}/restore.
        bulk_api.router(services.bulk_tasks, serializer, guarded),
        tasks_api.router(
            services.tasks,
            services.task_queries,
            serializer,
            guarded,
            admin,
            after_purge=purge_files,
        ),
        schedules_api.router(
            services.schedules,
            services.schedule_queries,
            schedule_serializer,
            guarded,
            admin,
            after_purge=purge_files,
        ),
        wiki_api.router(services.wiki, guarded, admin, after_purge=purge_files),
        timeline_api.router(services.timeline_queries, services.timeline, services.shift, guarded),
        ordering_api.router(services.ordering, serializer, guarded),
        dependencies_api.router(services.dependencies, guarded),
        attachments_api.router(services.attachments, guarded, read_session_again),
        mentions_api.router(services.mentions, guarded),
        comments_api.router(services.comments, guarded),
        questions_api.router(
            services.questions,
            guarded,
            lambda _: services.proposals.waiting_for_people(),
            lambda _: services.team.sessions.stuck_by_project(),
            lambda request: services.orbit_questions.by_project() if is_admin(request) else {},
        ),
        proposals_api.router(
            services.proposals,
            lambda ids: {n.id: n.title for n in services.numbers.many(ids).values() if n.is_page or not n.in_trash},
            guarded,
        ),
        reports_api.router(services.reports, guarded),
        projects_api.router(services.projects, guarded, admin),
        actors_api.router(services.actors, guarded, server.db_path, server.mcp_url, admin),
        roster_api.router(services.roster, guarded, admin),
        accounts_api.router(services.accounts, guarded, checks, server.secure_cookies),
        settings_api.router(services.settings, guarded, admin),
        backups_api.router(backups, admin),
        speech_api.router(SpeechFolder(server.db_path), server.speech, guarded),
        team_api.router(services.team, guarded, live, lambda request: still_signed_in(services.accounts, request)),
        orbit_api.router(services.orbit, guarded, admin, private_folders),
        orbit_run_api.router(
            services.orbit,
            guarded,
            admin,
            is_admin,
            wire,
            services.orbit_questions.count,
        ),
        orbit_questions_api.router(services.orbit_questions, guarded, admin, tell_answered),
        orbit_log_api.router(services.orbit.copy_of, guarded, admin, orbit_folder),
    ):
        app.include_router(router)

    mount_ui(app, static_dir)
    return app
