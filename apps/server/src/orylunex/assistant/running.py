"""What the runner of a team says with its PM's token (assistant/agent_routes.py): it opens, renews and ends the
sessions, reports the code each task has, and merges what was agreed. Internal tools: no agent sees or calls them."""

from typing import Annotated, Any, Literal

from pydantic import Field, model_validator

from orylunex.assistant.access.binding import Access
from orylunex.assistant.access.records import CONFLICTS, REFUSED, UNFIT
from orylunex.assistant.access.refs import ActorRef, ProjectCode, ProposalRef, TaskRef
from orylunex.assistant.toolbox import Tool
from orylunex.core.errors import InvalidError
from orylunex.core.http import Id, StrictBody

Commit = Annotated[str, Field(pattern=r"^([0-9a-f]{40}|[0-9a-f]{64})$")]
FileName = Annotated[str, Field(min_length=1, max_length=300)]
Files = Annotated[list[FileName], Field(min_length=1, max_length=1_000)]


class OpenInput(StrictBody):
    project: ProjectCode
    kind: Literal["lead", "work"]
    actor: ActorRef
    task: TaskRef | None = None

    @model_validator(mode="after")
    def _one(self) -> "OpenInput":
        if (self.kind == "work") != (self.task is not None):
            raise InvalidError("kind work has a task, any other none")
        return self


class SessionIdInput(StrictBody):
    id: Id


class CodeInput(StrictBody):
    task: TaskRef
    commit: Commit | None


class UnmergedInput(StrictBody):
    task: TaskRef
    commit: Commit


class BeginMergeInput(StrictBody):
    id: ProposalRef


class EndMergeInput(StrictBody):
    """How a merge went: the commit is in the branch, or the files that conflict or that the owner refused, or why
    it is a commit nobody can use."""

    id: ProposalRef
    commit: Commit | None = None
    conflicts: Files | None = None
    refused: Files | None = None
    unfit: Files | None = None

    @model_validator(mode="after")
    def _one(self) -> "EndMergeInput":
        said = (self.conflicts, self.refused, self.unfit)
        if sum(v is not None for v in (self.commit, *said)) != 1:
            raise InvalidError("Give one of commit, conflicts, refused and unfit")
        if not all(name.isprintable() for names in said for name in names or ()):
            raise InvalidError("A file name is one line")
        return self


class Running:
    def __init__(self, access: Access):
        self._a = access

    def open(self, data: OpenInput) -> dict[str, Any]:
        project_id = self._a.resolved.project(data.project)
        return self._a.records.open(project_id, data.project.strip().upper(), data.kind, data.actor, data.task)

    def renew(self, data: SessionIdInput) -> dict[str, Any]:
        return self._a.records.renew(data.id)

    def end(self, data: SessionIdInput) -> dict[str, Any]:
        return self._a.records.end(data.id)

    def code(self, data: CodeInput) -> dict[str, Any]:
        return self._a.records.code(data.task, data.commit)

    def unmerged(self, data: UnmergedInput) -> dict[str, Any]:
        return self._a.records.unmerged(data.task, data.commit)

    def begin_merge(self, data: BeginMergeInput) -> dict[str, Any]:
        return self._a.records.begin_merge(data.id, self._a.resolved.proposals[data.id])

    def end_merge(self, data: EndMergeInput) -> dict[str, Any]:
        records, project_id = self._a.records, self._a.resolved.proposals[data.id]
        if data.commit is not None:
            return records.merged(data.id, project_id, data.commit)
        if data.conflicts is not None:
            return records.not_merged(data.id, project_id, data.conflicts, CONFLICTS)
        if data.refused is not None:
            return records.not_merged(data.id, project_id, data.refused, REFUSED)
        return records.not_merged(data.id, project_id, data.unfit or [], UNFIT)

    def tools(self) -> list[Tool[Any]]:
        def tool(name: str, description: str, model: type[Any], run: Any) -> Tool[Any]:
            return Tool(name, description, model, run, internal=True, records=True)

        return [
            tool("open_session", "A token for one session.", OpenInput, self.open),
            tool("renew_session", "The session still runs.", SessionIdInput, self.renew),
            tool("end_session", "The session ended.", SessionIdInput, self.end),
            tool("report_code", "The code of a task.", CodeInput, self.code),
            tool("left_unmerged", "A task was closed without its code.", UnmergedInput, self.unmerged),
            tool("begin_merge", "A merge begins.", BeginMergeInput, self.begin_merge),
            tool("end_merge", "How a merge went.", EndMergeInput, self.end_merge),
        ]
