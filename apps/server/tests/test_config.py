"""The configuration of the web app, read once from the environment."""

from pathlib import Path

import pytest

from orylunex import config
from orylunex.app import create_app


def test_the_paths_given_win_over_the_environment():
    environ = {"ORYLUNEX_DB": "/srv/org.db", "ORYLUNEX_SECURE_COOKIES": "1", "ORYLUNEX_HOST": "10.8.0.1"}
    read = config.load(environ=environ)
    assert (read.db_path, read.files_dir) == (Path("/srv/org.db"), Path("/srv/attachments"))
    assert read.secure_cookies and "10.8.0.1" in read.allowed_hosts
    given = config.load("/other/plan.db", "/other/files", environ)
    assert (given.db_path, given.files_dir) == (Path("/other/plan.db"), Path("/other/files"))


@pytest.mark.parametrize("environ", [{}, {"ORYLUNEX_DB": ""}])
def test_the_default_database_is_in_the_home_folder_whatever_the_current_one(tmp_path, monkeypatch, environ):
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.chdir(tmp_path)
    read = config.load(environ=environ)
    folder = tmp_path / "home" / ".orylunex"
    assert (read.db_path, read.files_dir) == (folder / "orylunex.db", folder / "attachments")


def test_a_variable_that_cannot_be_read_stops_the_app_before_it_makes_a_database(tmp_path, monkeypatch):
    monkeypatch.setenv("ORYLUNEX_SCHEDULER_INTERVAL", "often")
    with pytest.raises(ValueError, match="ORYLUNEX_SCHEDULER_INTERVAL"):
        create_app(tmp_path / "org.db")
    assert not (tmp_path / "org.db").exists()
