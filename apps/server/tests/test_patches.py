"""The fields an update accepts are declared twice, for mypy (a TypedDict, which the services take) and for the HTTP
body: mypy does not see the fields of a body that reach a service, so both must name the same ones."""

from typing import get_type_hints

import pytest
from pydantic import BaseModel

from orylunex.assistant.inputs import TaskChange
from orylunex.core.http import VersionedBody
from orylunex.projects.api import ProjectUpdate
from orylunex.projects.models import ProjectPatch
from orylunex.schedules.api import ScheduleUpdate
from orylunex.schedules.models import SchedulePatch
from orylunex.settings.api import SettingsUpdate
from orylunex.settings.models import SettingsPatch
from orylunex.tasks.api import TaskUpdate
from orylunex.tasks.bulk import BulkPatch
from orylunex.tasks.bulk_api import BulkChanges
from orylunex.tasks.models import TaskPatch

BODIES = [
    (ProjectUpdate, ProjectPatch),
    (SettingsUpdate, SettingsPatch),
    (ScheduleUpdate, SchedulePatch),
    (TaskUpdate, TaskPatch),
]


def differing_fields(body: type[BaseModel], patch: type) -> set[str]:
    return (set(body.model_fields) - {"version"}) ^ set(get_type_hints(patch))


@pytest.mark.parametrize(("body", "patch"), BODIES, ids=[patch.__name__ for _, patch in BODIES])
def test_a_body_sends_the_fields_its_service_takes(body, patch):
    assert differing_fields(body, patch) == set()


def test_a_bulk_change_sends_the_fields_its_service_takes():
    """Beside the tags, which it adds and removes: each task ends with its own."""
    assert differing_fields(BulkChanges, BulkPatch) == {"add_tags", "remove_tags"}
    assert set(get_type_hints(BulkPatch)) < set(get_type_hints(TaskPatch))


def test_an_agent_changes_the_fields_of_a_task_except_its_project():
    assert differing_fields(TaskChange, TaskPatch) == {"id", "project_id"}


def test_a_field_declared_on_one_side_only_is_found():
    class WithMore(ProjectUpdate):
        planted: str | None = None

    class WithLess(VersionedBody):
        name: str | None = None

    assert differing_fields(WithMore, ProjectPatch) == {"planted"}
    assert differing_fields(WithLess, ProjectPatch) == {"description", "color", "code"}
