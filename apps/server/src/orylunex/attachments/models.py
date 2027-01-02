from dataclasses import dataclass
from datetime import datetime
from typing import Any


@dataclass
class Attachment:
    """A file attached to a task or a page. The bytes live in the file store under `storage_key`."""

    id: int | None
    task_id: int
    filename: str
    content_type: str
    size: int
    sha256: str
    storage_key: str
    created_at: datetime | None = None
    added_by: dict[str, Any] | None = None
    """Who added it; None for one added before this was recorded, and for an author without a name."""

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "task_id": self.task_id,
            "filename": self.filename,
            "content_type": self.content_type,
            "size": self.size,
            "sha256": self.sha256,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "added_by": self.added_by,
        }


@dataclass(frozen=True)
class StoredFile:
    """A checked file whose bytes are on disk but that no attachment refers to yet."""

    filename: str
    content_type: str
    size: int
    sha256: str
    storage_key: str
