"""What the tests of the assistant share besides fixtures (tests are not a package: imported by name)."""

from orylunex.actors.models import actor_ref
from orylunex.assistant.executor import ToolExecutor
from orylunex.assistant.features import Features
from orylunex.services import build_services


class SameDatabase:
    """The policy of the tests: the one database of the test, never closed by the gateway."""

    def __init__(self, db):
        self._db = db

    def database(self, write):
        return self._db

    def checking(self):
        return self._db

    def watching(self):
        return self._db

    def reset(self):
        pass

    def close(self):
        pass


def executor_of(db, files, clock):
    """What runs the proposals made on a database, as the web app and `orylunex mcp` build it."""

    def features(database, actor):
        return features_of(build_services(database, files, clock=clock, via="assistant", actor=actor_ref(actor)))

    return ToolExecutor(db, features)


def features_of(services) -> Features:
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
