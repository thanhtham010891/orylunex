"""What the server creates is for its own system user only."""

import os

import pytest

from orylunex.core.db import Database
from orylunex.core.files import readable_by_others


def mode(path):
    return path.stat().st_mode & 0o777


@pytest.fixture(autouse=True)
def usual_umask():
    old = os.umask(0o022)
    yield
    os.umask(old)


def test_a_new_database_its_log_and_its_folders_are_private(tmp_path):
    """The folders it had to make on the way too."""
    path = tmp_path / "home" / "data" / "org.db"
    db = Database(path)
    try:
        db.migrate()
        for file in (path, path.with_name("org.db-wal"), path.with_name("org.db-shm")):
            assert mode(file) == 0o600, file
        assert (mode(path.parent), mode(path.parent.parent)) == (0o700, 0o700)
    finally:
        db.close()


def test_what_exists_keeps_its_mode(tmp_path):
    folder = tmp_path / "shared"
    folder.mkdir(mode=0o755)
    path = folder / "org.db"
    Database(path).close()
    path.chmod(0o644)
    Database(path).close()
    assert (mode(folder), mode(path)) == (0o755, 0o644)
    assert (readable_by_others(folder), readable_by_others(path)) == (0o700, 0o600)
    path.chmod(0o640)
    assert readable_by_others(path) == 0o600
    path.chmod(0o600)
    assert readable_by_others(path) is None
    assert readable_by_others(folder / "none") is None


def test_attachments_are_private(client, tmp_path, add_task):
    task = add_task(client)
    sent = client.post(f"/api/tasks/{task['id']}/attachments", files={"file": ("a.txt", b"hello", "text/plain")})
    assert sent.status_code == 201, sent.text
    root = tmp_path / "files"
    assert mode(root) == 0o700
    made = list(root.rglob("*"))
    assert made
    assert {mode(p) for p in made if p.is_file()} == {0o600}
    assert {mode(p) for p in made if p.is_dir()} <= {0o700}
