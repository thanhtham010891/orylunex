"""The rules of a list of statuses: a project's, and the org's default ones."""

from dataclasses import replace
from typing import Any

from orylunex.core.errors import InvalidError
from orylunex.core.status import CATEGORIES
from orylunex.core.text import clean_required, name_key
from orylunex.projects.models import MAX_PROJECT_STATUSES, MAX_STATUS_NAME_LENGTH, PROJECT_COLORS, ProjectStatus


def clean_color(color: str) -> str:
    if color not in PROJECT_COLORS:
        raise InvalidError(f"Color must be one of: {', '.join(PROJECT_COLORS)}")
    return color


def clean_status_list(
    items: list[dict[str, Any]], project_id: int = 0, current: dict[int, ProjectStatus] | None = None
) -> list[ProjectStatus]:
    """Validate a whole list of statuses and put it in display order: grouped by
    category, keeping the order given inside each category. `current`: the project's statuses that items may keep
    by `id` (none for the org's default statuses)."""
    current = current or {}
    if len(items) > MAX_PROJECT_STATUSES:
        raise InvalidError(f"A project has at most {MAX_PROJECT_STATUSES} statuses")
    cleaned: list[ProjectStatus] = []
    seen_ids: set[int] = set()
    for item in items:
        status_id = item.get("id")
        name = clean_required(item.get("name", ""), "Name", MAX_STATUS_NAME_LENGTH)
        color = clean_color(item.get("color", ""))
        category = item.get("category")
        if category not in CATEGORIES:
            raise InvalidError(f"Category must be one of: {', '.join(CATEGORIES)}")
        if status_id is not None:
            if status_id not in current:
                raise InvalidError(f"Status {status_id} is not a status of this project")
            if status_id in seen_ids:
                raise InvalidError(f"Status {status_id} is listed twice")
            if current[status_id].category != category:
                raise InvalidError("The category of a status cannot change: delete it and add another")
            seen_ids.add(status_id)
        cleaned.append(ProjectStatus(status_id, project_id, name, color, category))
    folded = [name_key(s.name) for s in cleaned]
    if len(set(folded)) != len(folded):
        raise InvalidError("Status names must be unique in a project")
    ordered: list[ProjectStatus] = []
    for category in CATEGORIES:
        group = [s for s in cleaned if s.category == category]
        if not group:
            raise InvalidError(f"Each category needs at least one status: add one to '{category}'")
        ordered += [replace(s, position=i) for i, s in enumerate(group)]
    return ordered


def clean_default_statuses(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The org's default statuses: a project's rules, without ids, as
    {name, color, category, position} in display order."""
    if any(item.get("id") is not None for item in items):
        raise InvalidError("Default statuses have no id")
    return [
        {"name": s.name, "color": s.color, "category": s.category, "position": s.position}
        for s in clean_status_list(items)
    ]
