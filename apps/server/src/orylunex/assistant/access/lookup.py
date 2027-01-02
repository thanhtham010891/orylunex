"""Where the things an id names are: what the input and output checks of a call ask (refs.py, egress.py, redact.py).
One query per kind of thing. A task hidden from the agent, and what is on it, is as one that does not exist."""

from collections.abc import Iterable

from orylunex.actors.models import ActorKind
from orylunex.assistant.access.rights import Rights
from orylunex.assistant.features import Features


class Lookup:
    def __init__(self, features: Features, rights: Rights):
        self._f = features
        self._rights = rights

    def _seen(self, tasks: dict[int, int | None]) -> dict[int, int | None]:
        return {i: project for i, project in tasks.items() if i not in self._rights.hidden} if tasks else tasks

    def active_tasks(self, ids: Iterable[int]) -> dict[int, int | None]:
        """{task id: project id (None: Home)} of the active tasks among `ids`."""
        return self._seen(self._f.queries.active_project_ids(ids))

    def any_tasks(self, ids: Iterable[int]) -> dict[int, int | None]:
        """{task id: project id (None: Home)} of the tasks among `ids` that exist, in the trash too."""
        return self._seen(self._f.queries.project_ids(ids))

    def pages(self, ids: Iterable[int]) -> dict[int, int]:
        """{page id: project id} of the active pages of the wikis among `ids`. Agents see every page of their
        projects."""
        return self._f.wiki.places(ids)

    def statuses(self, ids: Iterable[int]) -> dict[int, int]:
        """{status id: project id} of the statuses among `ids`."""
        return self._f.projects.status_projects(ids)

    def status_categories(self, ids: Iterable[int]) -> dict[int, str]:
        """{status id: its category} of the statuses among `ids`."""
        return self._f.projects.status_categories(ids)

    def attachments(self, ids: Iterable[int]) -> dict[int, int | None]:
        """{attachment id: project id of its task (None: Home) or page} of those among `ids` on active ones."""
        found = self._f.attachments.places(ids)
        return {i: project for i, (task, project) in found.items() if task not in self._rights.hidden}

    def questions(self, ids: Iterable[int]) -> dict[int, tuple[int | None, int | None]]:
        """{question id: (project id of its task (None: Home), its recipient's actor id (None: the people))} of the
        questions among `ids` whose task is active."""
        found = self._f.questions.where(list(ids))
        return {i: (project, to) for i, (project, to, task) in found.items() if task not in self._rights.hidden}

    def proposals(self, ids: Iterable[int]) -> dict[int, int]:
        """{proposal id: project id} of the proposals among `ids`."""
        return self._f.proposals.projects_of(ids)

    def actors(self, ids: Iterable[int], projects: frozenset[int]) -> set[int]:
        """The ids among `ids` of the actors an agent of `projects` sees: the people, and the agents that share one of
        them (its team). Any other actor is as one that does not exist."""
        return {a.id for a in self._f.actors.many(set(ids)) if a.kind == ActorKind.HUMAN or projects & set(a.projects)}
