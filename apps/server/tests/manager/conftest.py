import shutil
import sys
import tempfile
from pathlib import Path

import pytest
from manager_stage import Stage

from orylunex.core.db import Database
from orylunex.services import build_services

sys.path.insert(0, str(Path(__file__).parents[1] / "runner"))

from runner_web import Orbit
from runner_world import STEERING, commit, git


@pytest.fixture(scope="session")
def template(tmp_path_factory):
    folder = tmp_path_factory.mktemp("template")
    git(folder, "init", "-q", "-b", "main")
    git(folder, "config", "user.name", "Owner")
    git(folder, "config", "user.email", "owner@example.com")
    commit(folder, ".gitignore", "*.log\n")
    commit(folder, STEERING, "Be careful.\n")
    commit(folder, "a.txt", "one\n")
    return folder


@pytest.fixture
def stage(tmp_path, template, monkeypatch):
    top = Path(tempfile.mkdtemp(prefix="orb"))  # that of pytest is too long for a socket
    shop = shutil.copytree(template, tmp_path / "shop")
    orbit = Orbit(top, shop, {40: [1, 2]})
    (orbit.home / ".orylunex").mkdir(mode=0o700)
    monkeypatch.setenv("HOME", str(orbit.home))
    monkeypatch.setenv("SHELL", "/bin/sh")
    monkeypatch.setattr("orylunex.manager.server.HEARTBEAT", 0.5)
    path = orbit.home / ".orylunex" / "orylunex.db"
    db = Database(path)
    made = Stage(orbit, build_services(db, top / "files"), db, path)
    yield made
    made.close()
    orbit.end()
    db.close()
    shutil.rmtree(top)
