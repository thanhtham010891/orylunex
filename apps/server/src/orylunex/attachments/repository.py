import builtins
import sqlite3
from collections.abc import Iterable

from orylunex.attachments.models import Attachment
from orylunex.core.repository import MAX_IDS_PER_QUERY, Repository, dt, id_chunks, inserted_id, iso, scalar_int

_FILES = (
    "SELECT f.id, f.task_id, f.filename, f.content_type, f.size, f.sha256, f.storage_key, f.created_at, f.added_by,"
    " a.name AS adder_name, a.kind AS adder_kind FROM attachments f LEFT JOIN actors a ON a.id = f.added_by"
)


def _row_to_attachment(row: sqlite3.Row) -> Attachment:
    return Attachment(
        id=row["id"],
        task_id=row["task_id"],
        filename=row["filename"],
        content_type=row["content_type"],
        size=row["size"],
        sha256=row["sha256"],
        storage_key=row["storage_key"],
        created_at=dt(row["created_at"]),
        added_by=None
        if row["added_by"] is None
        else {"id": row["added_by"], "name": row["adder_name"], "kind": row["adder_kind"]},
    )


class AttachmentRepository(Repository):
    """Attachment metadata. Rows are removed with their task (ON DELETE CASCADE); the stored files
    are cleaned up by AttachmentService.remove_deleted()."""

    def list(self, task_id: int) -> list[Attachment]:
        rows = self._db.query(f"{_FILES} WHERE f.task_id = ? ORDER BY f.id", (task_id,))
        return [_row_to_attachment(r) for r in rows]

    def get(self, attachment_id: int) -> Attachment | None:
        rows = self._db.query(f"{_FILES} WHERE f.id = ?", (attachment_id,))
        return _row_to_attachment(rows[0]) if rows else None

    def count(self, task_id: int) -> int:
        return scalar_int(self._db.query("SELECT COUNT(*) FROM attachments WHERE task_id = ?", (task_id,)))

    def counts(self, task_ids: Iterable[int]) -> dict[int, int]:
        """{task_id: number of files} for those of `task_ids` that have any."""
        result: dict[int, int] = {}
        for marks, chunk in id_chunks(task_ids):
            rows = self._db.query(
                f"SELECT task_id, COUNT(*) FROM attachments WHERE task_id IN ({marks}) GROUP BY task_id", chunk
            )
            result.update({r[0]: r[1] for r in rows})
        return result

    def places(self, attachment_ids: Iterable[int]) -> dict[int, tuple[int, int | None]]:
        """{attachment id: (its task or page, the project of that (None: Home))} of those on an active one."""
        result: dict[int, tuple[int, int | None]] = {}
        for marks, chunk in id_chunks(attachment_ids):
            rows = self._db.query(
                "SELECT a.id, a.task_id, t.project_id FROM attachments a JOIN tasks t ON t.id = a.task_id"
                f" WHERE a.id IN ({marks}) AND t.deleted_at IS NULL",
                chunk,
            )
            result.update({r["id"]: (r["task_id"], r["project_id"]) for r in rows})
        return result

    def total_size(self) -> int:
        """Bytes of all the files, those of tasks in the trash included."""
        return scalar_int(self._db.query("SELECT COALESCE(SUM(size), 0) FROM attachments"))

    def add(self, attachment: Attachment, added_by: int | None) -> Attachment:
        with self._db.transaction() as conn:
            cur = conn.execute(
                "INSERT INTO attachments (task_id, filename, content_type, size, sha256, storage_key, created_at,"
                " added_by)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    attachment.task_id,
                    attachment.filename,
                    attachment.content_type,
                    attachment.size,
                    attachment.sha256,
                    attachment.storage_key,
                    iso(attachment.created_at),
                    added_by,
                ),
            )
        return self.get(inserted_id(cur)) or attachment

    def delete(self, attachment_id: int) -> bool:
        """Delete one row. Its key stays in `deleted_files` until the file is deleted too."""
        with self._db.transaction() as conn:
            row = conn.execute("SELECT storage_key FROM attachments WHERE id = ?", (attachment_id,)).fetchone()
            if row is None:
                return False
            conn.execute("DELETE FROM attachments WHERE id = ?", (attachment_id,))
        return True

    def deleted_keys(self, limit: int = MAX_IDS_PER_QUERY) -> builtins.list[str]:
        """Keys of deleted attachment rows, whose files are still to delete (migration 3)."""
        return [r[0] for r in self._db.query("SELECT storage_key FROM deleted_files LIMIT ?", (limit,))]

    def forget_deleted(self, keys: builtins.list[str]) -> None:
        """The files of `keys` are deleted: their keys leave `deleted_files`."""
        if keys:
            with self._db.transaction() as conn:
                conn.execute(f"DELETE FROM deleted_files WHERE storage_key IN ({', '.join('?' * len(keys))})", keys)
