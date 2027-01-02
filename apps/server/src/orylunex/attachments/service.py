"""Files attached to tasks and pages. The original filename is only kept as metadata."""

import hashlib
import shutil
from collections.abc import Callable, Iterable
from datetime import datetime
from pathlib import Path

from orylunex.attachments.checks import (
    MAX_ATTACHMENTS_PER_TASK,
    FileTooLargeError,
    SizeLimits,
    clean_filename,
    detect_content_type,
)
from orylunex.attachments.models import Attachment, StoredFile
from orylunex.attachments.repository import AttachmentRepository
from orylunex.attachments.storage import FileStore
from orylunex.core.clock import Clock, utcnow
from orylunex.core.errors import InvalidError, NotFoundError, TooLargeError
from orylunex.history.repository import EventRepository
from orylunex.tasks.numbers import Numbered, NumberRepository
from orylunex.tasks.repository import TaskRepository

# An upload that would leave less than this free on the disk is refused: a full disk stops the database too.
MIN_FREE_DISK_BYTES = 256 * 1024 * 1024


class AttachmentNotFoundError(NotFoundError):
    pass


class StorageFullError(TooLargeError):
    """413: the files of the org, or the disk, have no room for this one."""


def disk_free(path: Path) -> int:
    """Free bytes on the disk of `path`, or of its nearest folder that exists (the files folder is made on first
    upload)."""
    while not path.exists() and path != path.parent:
        path = path.parent
    return shutil.disk_usage(path).free


def _amount(size: int) -> str:
    if size >= 1024**3:
        return f"{size / 1024**3:.1f} GB"
    return f"{size / 1024**2:.0f} MB" if size >= 1024**2 else f"{size} bytes"


class AttachmentService:
    """Files attached to an active task or page. Changes are recorded in its history. They raise the version of a page,
    of which they are an edit, and not that of a task."""

    def __init__(
        self,
        attachments: AttachmentRepository,
        store: FileStore,
        tasks: TaskRepository,
        numbers: NumberRepository,
        events: EventRepository,
        clock: Clock = utcnow,
        max_total_bytes: int | None = None,
        size_limits: SizeLimits | None = None,
        *,
        page_changed: Callable[[int, datetime], int],
    ):
        """`page_changed`: called in the transaction that adds a file to a page or deletes one; returns the version the
        page has then. `max_total_bytes`: the most all files may take together (ORYLUNEX_MAX_FILES_MB); None: no
        limit."""
        self._attachments = attachments
        self._store = store
        self._tasks = tasks
        self._numbers = numbers
        self._page_changed = page_changed
        self._events = events
        self._clock = clock
        self._max_total = max_total_bytes
        self.size_limits = size_limits or SizeLimits()

    def _changed(self, holder: Numbered, now: datetime) -> int | None:
        """Says so to the task or the page; returns the new version of a page."""
        if holder.is_page:
            return self._page_changed(holder.id, now)
        self._tasks.touch(holder.id, now)
        return None

    def _get(self, task_id: int, attachment_id: int) -> Attachment:
        self._numbers.active(task_id)
        attachment = self._attachments.get(attachment_id)
        if attachment is None or attachment.task_id != task_id:
            raise AttachmentNotFoundError(f"Attachment {attachment_id} not found in task {task_id}")
        return attachment

    def list(self, task_id: int) -> list[Attachment]:
        self._numbers.active(task_id)
        return self._attachments.list(task_id)

    def counts(self, task_ids: Iterable[int]) -> dict[int, int]:
        """{task_id: number of files} for those of `task_ids` that have any."""
        return self._attachments.counts(task_ids)

    def places(self, attachment_ids: Iterable[int]) -> dict[int, tuple[int, int | None]]:
        """{attachment id: (its task, the project of that (None: Home))} of those on an active task."""
        return self._attachments.places(attachment_ids)

    def get(self, task_id: int, attachment_id: int) -> Attachment:
        return self._get(task_id, attachment_id)

    def read(self, task_id: int, attachment_id: int) -> tuple[Attachment, bytes]:
        attachment = self._get(task_id, attachment_id)
        return attachment, self.read_file(attachment)

    def read_file(self, attachment: Attachment) -> bytes:
        """The bytes of `attachment`. Touches no table, so a request reads them after it lets go of the writer
        lock."""
        try:
            return self._store.read(attachment.storage_key)
        except FileNotFoundError:
            raise AttachmentNotFoundError(f"File of attachment {attachment.id} is missing") from None

    def file_path(self, attachment: Attachment) -> Path:
        """The file of `attachment`, for a download to send as it reads it. Touches no table, as `read_file`."""
        try:
            return self._store.file(attachment.storage_key)
        except FileNotFoundError:
            raise AttachmentNotFoundError(f"File of attachment {attachment.id} is missing") from None

    def add(self, task_id: int, filename: str, data: bytes) -> Attachment:
        return self.attach(task_id, self.store(filename, data))[0]

    def store(self, filename: str, data: bytes) -> StoredFile:
        """Check the file and write its bytes. Touches no table, so a request does it before it takes the writer
        lock; `attach` then inserts the row."""
        name = clean_filename(filename)
        limit = self.size_limits.of(name)
        if len(data) > limit:
            raise FileTooLargeError(f"File is larger than {_amount(limit)}")
        if not data:
            raise InvalidError("File is empty")
        content_type = detect_content_type(name, data)
        self.check_disk(len(data))
        digest = hashlib.sha256(data).hexdigest()
        key = self._store.save(data)
        return StoredFile(name, content_type, len(data), digest, key)

    def check_disk(self, size: int) -> None:
        """Refuses `size` more bytes that would leave too little of the disk."""
        if disk_free(self._store.root) - size < MIN_FREE_DISK_BYTES:
            raise StorageFullError(f"The disk is nearly full: an upload must leave {_amount(MIN_FREE_DISK_BYTES)} free")

    def discard(self, stored: StoredFile) -> None:
        """Delete a stored file whose row was not kept: refused, or rolled back with the transaction around `attach`."""
        self._store.delete(stored.storage_key)

    def attach(self, task_id: int, stored: StoredFile) -> tuple[Attachment, int | None]:
        """Insert the row of a stored file; with it, the new version of a page (None: a task). Its checks are
        in the same transaction (a unit of work, written out so that the file is deleted after the transaction, never
        inside it). The file is deleted if the row cannot be added."""
        try:
            with self._attachments.atomic():
                holder = self._numbers.active(task_id)
                if self._attachments.count(task_id) >= MAX_ATTACHMENTS_PER_TASK:
                    what = "page" if holder.is_page else "task"
                    raise InvalidError(f"A {what} can have at most {MAX_ATTACHMENTS_PER_TASK} attachments")
                if self._max_total is not None and self._attachments.total_size() + stored.size > self._max_total:
                    raise StorageFullError(f"Attachments can take at most {_amount(self._max_total)} in all")
                now = self._clock()
                attachment = self._attachments.add(
                    Attachment(
                        id=None,
                        task_id=task_id,
                        filename=stored.filename,
                        content_type=stored.content_type,
                        size=stored.size,
                        sha256=stored.sha256,
                        storage_key=stored.storage_key,
                        created_at=now,
                    ),
                    self._events.actor_id,
                )
                version = self._changed(holder, now)
                self._events.add(task_id, "attachment_added", {"filename": stored.filename, "size": stored.size}, now)
        except BaseException:
            self._store.delete(stored.storage_key)
            raise
        return attachment, version

    def delete(self, task_id: int, attachment_id: int) -> int | None:
        """Delete the row in one transaction with its checks, then the file, after the transaction. Returns the new
        version of a page (None: of a task)."""
        with self._attachments.atomic():
            attachment = self._get(task_id, attachment_id)
            now = self._clock()
            self._attachments.delete(attachment_id)
            version = self._changed(self._numbers.active(task_id), now)
            self._events.add(
                task_id, "attachment_deleted", {"filename": attachment.filename, "size": attachment.size}, now
            )
        self._store.delete(attachment.storage_key)
        self._attachments.forget_deleted([attachment.storage_key])
        return version

    def remove_deleted(self) -> int:
        """Delete the files of the attachment rows that were deleted, and only those: the folder is never listed, as
        another database may keep its files there too, or this one be an older copy of theirs. Run after the
        transaction. Returns how many keys were handled."""
        done = 0
        while keys := self._attachments.deleted_keys():
            for key in keys:
                self._store.delete(key)
            self._attachments.forget_deleted(keys)
            done += len(keys)
        return done
