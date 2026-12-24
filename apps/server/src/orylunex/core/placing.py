"""Where a task goes in a project (or Home) it comes into: on top of the manual order, in the default status of its
category. The one SQL text of each rule, for the statements of `tasks`, `projects` and `schedules` that place tasks, so
that they never disagree. The arguments are pieces of SQL, never values: their types list the only ones there are."""

from typing import Literal

ProjectSql = Literal["?", ":project", "NULL"]
CategorySql = Literal["?", "tasks.status"]


def top_position(project: ProjectSql) -> str:
    """The position above every task of `project` (NULL: Home), those in the trash included."""
    return f"(SELECT COALESCE(MIN(o.position), 1) - 1 FROM tasks o WHERE o.project_id IS {project})"


def default_status(project: ProjectSql, category: CategorySql) -> str:
    """The id of the first status of `category` in `project`; NULL if it has none."""
    return (
        f"(SELECT ps.id FROM project_statuses ps WHERE ps.project_id = {project} AND ps.category = {category}"
        " ORDER BY ps.position, ps.id LIMIT 1)"
    )
