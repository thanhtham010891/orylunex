"""The services an agent works through, and what runs its proposals once they are agreed: the web app and `orylunex mcp`
build both here. The assistant's packages are imported when they are first needed."""

from collections.abc import Callable
from pathlib import Path
from typing import TYPE_CHECKING

from orylunex import config
from orylunex.actors.models import Actor, actor_ref
from orylunex.core.clock import Clock, utcnow
from orylunex.core.db import Database
from orylunex.proposals.service import Executor
from orylunex.services import build_services

if TYPE_CHECKING:
    from orylunex.assistant.features import Features


def agent_features(files_dir: Path | str, clock: Clock = utcnow) -> Callable[[Database, Actor], "Features"]:
    """The services of the features over a database, recording their changes as the agent's."""

    def build(db: Database, agent: Actor) -> "Features":
        return _features(db, agent, files_dir, clock, proposal_executor(db, files_dir, clock))

    return build


def proposal_executor(db: Database, files_dir: Path | str, clock: Clock = utcnow) -> Executor:
    from orylunex.assistant.executor import ToolExecutor

    return ToolExecutor(db, lambda database, agent: _features(database, agent, files_dir, clock, None))


def _features(db: Database, agent: Actor, files_dir: Path | str, clock: Clock, executor: Executor | None) -> "Features":
    from orylunex.assistant.features import Features

    services = build_services(
        db,
        files_dir=files_dir,
        clock=clock,
        via="assistant",
        actor=actor_ref(agent),
        max_files_bytes=config.max_files_bytes(),
        executor=executor,
    )
    return Features(
        actors=services.actors,
        callers=services.callers,
        roster=services.roster,
        attachments=services.attachments,
        tasks=services.tasks,
        queries=services.task_queries,
        projects=services.projects,
        ordering=services.ordering,
        dependencies=services.dependencies,
        mentions=services.mentions,
        comments=services.comments,
        questions=services.questions,
        proposals=services.proposals,
        work=services.work,
        reports=services.reports,
        timeline=services.timeline_queries,
        shift=services.shift,
        settings=services.settings,
        team=services.team,
        whose=services.whose,
        wiki=services.wiki,
        clock=services.clock,
    )
