"""The fields of a task, and of the template of a schedule, as a request body takes them: one type each for the web API
and the tools of the agents, with the limits of tasks/fields.py."""

from typing import Annotated, Literal

from pydantic import Field, StrictStr

from orylunex.tasks.fields import MAX_DESCRIPTION_LENGTH, MAX_TAG_LENGTH, MAX_TAGS, MAX_TITLE_LENGTH

TAG_PATTERN = r"^[^\s,#]+$"

Title = Annotated[StrictStr, Field(max_length=MAX_TITLE_LENGTH)]
Description = Annotated[StrictStr, Field(max_length=MAX_DESCRIPTION_LENGTH)]
Tag = Annotated[StrictStr, Field(min_length=1, max_length=MAX_TAG_LENGTH, pattern=TAG_PATTERN)]
Tags = Annotated[list[Tag], Field(max_length=MAX_TAGS)]
# What a user can create, and the statuses a user can set (tasks/service.py says which of them for each type).
UserType = Literal["normal", "milestone"]
UserStatus = Literal["open", "in_progress", "pending", "done", "skipped"]
# Those of a task that is not a run: only a run can be skipped.
OwnStatus = Literal["open", "in_progress", "pending", "done"]
