"""The tools a PM changes a project itself with: its team, and its Brief, which a person agrees to. How the team works
together is the PM's to say, in words."""

from typing import Annotated, Any

from pydantic import Field, StrictBool, StrictStr, model_validator

from orylunex.actors.models import MAX_ABOUT_LENGTH, MAX_SPECIALTY_LENGTH, MAX_TEAMMATES
from orylunex.actors.roster import MAX_GIVEN_NAME, TeamChange, Wanted
from orylunex.assistant.access.binding import Access
from orylunex.assistant.access.refs import ActorRef, ProjectCode
from orylunex.assistant.inputs import Why
from orylunex.assistant.toolbox import RolledBack, Tool
from orylunex.assistant.views import compact
from orylunex.core.errors import InvalidError
from orylunex.core.http import StrictBody
from orylunex.projects.service import MAX_PROJECT_DESCRIPTION_LENGTH


class TeammateInput(StrictBody):
    id: Annotated[ActorRef | None, Field(description="A teammate already there, from `get_brief.team`")] = None
    name: Annotated[
        StrictStr | None,
        Field(max_length=MAX_GIVEN_NAME, description="A new teammate's name, one word: the project's code is added"),
    ] = None
    specialty: Annotated[
        StrictStr | None, Field(max_length=MAX_SPECIALTY_LENGTH, description="In a word or two (backend, review…)")
    ] = None
    about: Annotated[
        StrictStr,
        Field(min_length=1, max_length=MAX_ABOUT_LENGTH, description="What it is for: it and the team read this"),
    ]
    model: Annotated[StrictStr, Field(max_length=20, description="The model it runs on, such as sonnet")]

    @model_validator(mode="after")
    def _one(self) -> "TeammateInput":
        if (self.id is None) == (self.name is None):
            raise InvalidError("Give either id (already there) or name (new)")
        return self


class SetTeamInput(StrictBody):
    project: Annotated[ProjectCode, Field(description="The code of a project where you are the PM")]
    team: Annotated[
        list[TeammateInput], Field(max_length=MAX_TEAMMATES, description="Every teammate the project is to have")
    ]
    dry_run: Annotated[StrictBool, Field(description="true: show the outcome, change nothing")] = False
    why: Why = None


class SetBriefInput(StrictBody):
    project: Annotated[ProjectCode, Field(description="The code of a project where you are the PM")]
    brief: Annotated[
        StrictStr,
        Field(min_length=1, max_length=MAX_PROJECT_DESCRIPTION_LENGTH, description="Markdown: the whole new text"),
    ]
    why: Why = None


class Roster:
    def __init__(self, access: Access):
        self._a = access

    def set_team(self, data: SetTeamInput) -> dict[str, Any]:
        project_id = self._a.resolved.project(data.project)
        wanted = [Wanted(t.id, t.name, t.specialty, t.about, t.model) for t in data.team]
        outcome = _outcome(self._a.writes.set_team(project_id, wanted), trial=data.dry_run)
        if data.dry_run:
            raise RolledBack({"saved": False, **outcome})
        return {"saved": True, **outcome}

    def set_brief(self, data: SetBriefInput) -> dict[str, Any]:
        self._a.writes.set_brief(self._a.resolved.project(data.project), data.brief)
        return {"saved": True}

    def tools(self) -> list[Tool[Any]]:
        return [
            Tool(
                "set_team",
                "As the PM of a project, by its code: set its teammates, the agents that do its work. Give the whole"
                " list: one with an `id` stays, with what you say of it now; one with a `name` is new; one left out is"
                " dismissed, and its unfinished tasks are assigned to you. An admin limits how many there are at once"
                " and their models; a refusal says the limit. `about` says what a teammate is for: it allows nothing by"
                " itself. Agents that are not teammates are not touched. `dry_run` shows the outcome first.",
                SetTeamInput,
                self.set_team,
                writes=True,
                destructive=True,
                changes=lambda data: max(1, len(data.team)),
            ),
            Tool(
                "set_brief",
                "As the PM of a project, by its code: propose another text for its Brief, which a person agrees to. For"
                " when people told you something since that the Brief does not say, or that goes against it: they then"
                " need not write it twice. Keep their words, and change only what they said.",
                SetBriefInput,
                self.set_brief,
                writes=True,
                destructive=True,
                changes=lambda _data: 1,
            ),
        ]


def _outcome(change: TeamChange, *, trial: bool) -> dict[str, Any]:
    """The team after the change. The new teammates of a trial have no id that lasts: they are shown without."""
    return compact(
        {
            "team": [
                compact(
                    {
                        "id": None if trial and t.id in change.made else t.id,
                        "name": t.name,
                        "specialty": t.specialty,
                        "about": t.about,
                        "model": t.model,
                    }
                )
                for t in change.team
            ],
            "made": [t.name for t in change.team if t.id in change.made],
            "changed": [t.name for t in change.team if t.id in change.changed],
            "dismissed": [{"name": name, "tasks_to_you": tasks} for name, tasks in change.dismissed],
        }
    )
