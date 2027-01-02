"""Finding an active task: shared by the features attached to a task."""

from typing import Any

from orylunex.core.errors import NotFoundError
from orylunex.tasks.models import Task
from orylunex.tasks.repository import TaskRepository


class TaskNotFoundError(NotFoundError):
    pass


class TaskIsPageError(TaskNotFoundError):
    """The number names a page of a wiki, so that an old link to it can lead there."""

    code = "is_page"


def active_task(tasks: TaskRepository, task_id: int) -> Task:
    """An active task. Tasks in the trash are treated as not found."""
    task = tasks.get(task_id)
    if task is None and tasks.is_page(task_id):
        raise TaskIsPageError(f"{task_id} is a page of the wiki, not a task")
    if task is None or task.in_trash:
        raise TaskNotFoundError(f"Task {task_id} not found")
    return task


def task_ref(task: Task) -> dict[str, Any]:
    """How a task is referred to in history events and conflict details."""
    return {"id": task.id, "title": task.title}
