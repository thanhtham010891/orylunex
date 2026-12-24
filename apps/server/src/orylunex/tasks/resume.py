"""A pending task back from its resume date: the status it left."""

from dataclasses import replace
from datetime import datetime

from orylunex.projects.repository import ProjectRepository
from orylunex.tasks.models import Task, TaskStatus


def resumed(task: Task, projects: ProjectRepository, now: datetime) -> Task:
    """The task in the status it left: in a project, the very project status it had if that is still one of the
    project's and of the same category, else the project's default of that category. Its resume fields are cleared."""
    status = task.resume_status or TaskStatus.OPEN
    status_id = None
    if task.project_id is not None:
        kept = projects.status(task.resume_status_id) if task.resume_status_id else None
        if kept is not None and kept.project_id == task.project_id and kept.category == status.value:
            status_id = kept.id
        else:
            status_id = projects.default_status_id(task.project_id, status.value)
    return replace(
        task,
        status=status,
        status_id=status_id,
        resume_on=None,
        resume_status=None,
        resume_status_id=None,
        updated_at=now,
    )
