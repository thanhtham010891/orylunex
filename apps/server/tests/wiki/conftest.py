import pytest
from wiki_rules import check_wiki

from orylunex.core.acting import acting


@pytest.fixture(autouse=True)
def rules_hold(db):
    """After each test, the rules of the wiki still hold."""
    yield
    check_wiki(db)


@pytest.fixture
def wiki(services):
    return services.wiki


@pytest.fixture
def project(services):
    return services.projects.add("Theatre").id


@pytest.fixture
def pm(services, project):
    return services.actors.add_agent("pm-bot", {project: "pm"}).actor


@pytest.fixture
def as_agent(pm):
    """A block of it acts as the PM."""
    return lambda: acting(pm.to_dict(), "assistant")


@pytest.fixture
def titles(wiki, project):
    """The tree, as lines: each page after the one above it, two spaces further in."""

    def lines(of: int | None = None) -> list[str]:
        pages = wiki.tree(of or project)

        def below(parent: int | None, indent: str) -> list[str]:
            return [
                line for p in pages if p.parent_id == parent for line in (indent + p.title, *below(p.id, indent + "  "))
            ]

        return below(None, "")

    return lines
