"""An app with its admin signed in, and what the tests of accounts read behind it."""

import pytest
from fastapi.testclient import TestClient
from signing import SCRIPT_HEADERS, accounts_of, join, make_app, signed_in


@pytest.fixture
def app(tmp_path, static_dir, clock):
    return make_app(tmp_path / "org.db", static_dir=static_dir, files_dir=tmp_path / "files", clock=clock)


@pytest.fixture
def admin(app):
    with signed_in(app, headers=SCRIPT_HEADERS) as client:
        yield client


@pytest.fixture
def member(app, admin):
    """A member named bob, signed in."""
    return join(app, admin, "bob")


@pytest.fixture
def visitor(app, admin):
    """A browser that never signed in; an admin is set up."""
    return TestClient(app, headers=SCRIPT_HEADERS)


@pytest.fixture
def accounts(app, clock):
    """The accounts of the app's database, as the command line reaches them."""
    return accounts_of(app.state.db, clock)
