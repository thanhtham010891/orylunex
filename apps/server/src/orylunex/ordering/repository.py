"""Stored manual order of tasks: `tasks.position`, one order per project (and one for Home), lowest first."""

from orylunex.core.repository import Repository


class OrderRepository(Repository):
    def place(self, task_id: int, anchor_id: int, after: bool) -> None:
        """Put a task right before (or after) `anchor_id`, a task of the same project. Only the tasks between its
        old and its new place move, by one, the ones in the trash too: restored, they are back where they were."""
        rows = self._db.query("SELECT id, project_id, position FROM tasks WHERE id IN (?, ?)", (task_id, anchor_id))
        by_id = {row["id"]: row for row in rows}
        project_id = by_id[task_id]["project_id"]
        old, anchor = by_id[task_id]["position"], by_id[anchor_id]["position"]
        if old > anchor:  # up: the tasks it passes go down by one
            target = anchor + 1 if after else anchor
            first, last, step = target, old, 1
        else:
            target = anchor if after else anchor - 1
            first, last, step = old, target, -1
        with self._db.transaction() as conn:
            conn.execute(
                "UPDATE tasks SET position = position + ? WHERE project_id IS ? AND position BETWEEN ? AND ?",
                (step, project_id, first, last),
            )
            conn.execute("UPDATE tasks SET position = ? WHERE id = ?", (target, task_id))
