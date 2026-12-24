"""What the tests of the assistant share besides fixtures (tests are not a package: imported by name)."""

from orylunex.assistant.features import Features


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


def features_of(services) -> Features:
    return Features(
        actors=services.actors,
        attachments=services.attachments,
        tasks=services.tasks,
        queries=services.task_queries,
        projects=services.projects,
        ordering=services.ordering,
        dependencies=services.dependencies,
        mentions=services.mentions,
        comments=services.comments,
        questions=services.questions,
        reports=services.reports,
        timeline=services.timeline_queries,
        shift=services.shift,
        settings=services.settings,
        team=services.team,
        clock=services.clock,
    )
