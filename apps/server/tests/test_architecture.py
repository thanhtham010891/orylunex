"""Import rules between the packages of orylunex.

Features form layers: a package may import only the packages listed for it (and itself). Only the
top-level modules (app, services, web, config, cli) know every feature; no package imports them.
Adding a package means adding it here. The web UI's layers are checked by ESLint
(apps/web/eslint.config.js, FEATURE_USES).
"""

import ast
import re
from pathlib import Path

import pytest

from orylunex.projects.models import Project
from orylunex.schedules.models import Schedule
from orylunex.tasks.models import Task

SRC = Path(__file__).parents[1] / "src" / "orylunex"

ALLOWED = {
    "core": set(),
    "actors": {"core"},
    # Who signs in. Its gate runs before every route, so nothing imports it: app.py hands `admin_only` to the routers.
    "accounts": {"core", "actors"},
    "contents": {"core"},
    "history": {"core"},
    "projects": {"core", "history"},
    "tasks": {"core", "history", "projects", "contents", "actors"},
    # Pages of the projects: rows of `tasks` that are no work, so no feature of the work knows them.
    "wiki": {"core", "actors", "contents", "history", "tasks"},
    "ordering": {"core", "tasks"},
    "dependencies": {"core", "history", "tasks"},
    "attachments": {"core", "history", "tasks"},
    # Copies the attached files with the database, by their names in it.
    "backups": {"core", "attachments"},
    "mentions": {"core", "tasks"},
    "comments": {"core", "history", "tasks"},
    "questions": {"core", "history", "tasks"},
    "proposals": {"core", "tasks", "actors"},
    "reports": {"core", "history", "actors"},
    "timeline": {"core", "tasks", "dependencies"},
    "schedules.rules": set(),
    "schedules": {"core", "history", "projects", "contents", "tasks", "schedules.rules"},
    "settings": {"core", "history", "schedules.rules"},
    # Reads only: what every actor works on and did, across the tasks, questions and history.
    "team": {"core", "actors", "history", "tasks"},
    # What turns recordings into text. The browser does that: this keeps the files, and hands them out.
    "speech": {"core"},
    # The configuration of a project's orbit. Reading its text is core.orbit_config: the runner reads it too.
    "orbit": {"core", "history", "projects"},
    # The runner of an orbit knows no database: it asks over HTTP.
    "runner": {"core"},
    # Runs one runner for each project, as the database says; manager_cli.py connects it to the settings.
    "manager": {"core", "actors", "projects", "orbit", "runner"},
    # The service of the system. It knows neither the settings nor the database's content: service_cli.py does.
    "background": set(),
    # The releases, and how this one was installed. upgrade_cli.py knows the service and the backups.
    "upgrade": set(),
    # The tools of an AI assistant answer questions about every feature, so it stands on top of them; none imports it.
    "assistant": {
        "core",
        "actors",
        "attachments",
        "history",
        "projects",
        "tasks",
        "ordering",
        "dependencies",
        "mentions",
        "comments",
        "questions",
        "proposals",
        "timeline",
        "settings",
        "team",
        "reports",
        "wiki",
    },
}


def unit_of(parts: list[str]) -> str:
    """The top-level name (package or module) of a module path; schedules.rules is a layer of its own."""
    return "schedules.rules" if parts[:2] == ["schedules", "rules"] else parts[0]


def imported_units(path: Path) -> set[str]:
    units = set()
    for node in ast.walk(ast.parse(path.read_text())):
        if isinstance(node, ast.Import):
            modules = [a.name for a in node.names]
        elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            modules = [node.module] if node.module != "orylunex" else [f"orylunex.{a.name}" for a in node.names]
        else:
            continue
        for module in modules:
            parts = module.split(".")
            if parts[0] == "orylunex" and len(parts) > 1:
                units.add(unit_of(parts[1:]))
    return units


def package_modules():
    """The modules of every package, and those of assistant/access (they belong to the assistant)."""
    for path in sorted([*SRC.glob("*/*.py"), *SRC.glob("assistant/access/*.py")]):
        if path.parent.name == "static":
            continue
        yield path


def own_unit(path: Path) -> str:
    return unit_of(list(path.relative_to(SRC).with_suffix("").parts))


def test_every_package_has_rules():
    packages = {p.name for p in SRC.iterdir() if p.is_dir() and (p / "__init__.py").exists()}
    assert packages <= set(ALLOWED), f"Add import rules for: {sorted(packages - set(ALLOWED))}"


@pytest.mark.parametrize("path", list(package_modules()), ids=lambda p: p.relative_to(SRC).as_posix())
def test_package_imports_follow_layers(path):
    own = own_unit(path)
    forbidden = imported_units(path) - ALLOWED[own] - {own}
    assert not forbidden, f"{own} must not import {sorted(forbidden)}"


def test_rules_reject_a_forbidden_import(tmp_path):
    """The check itself works: core importing a feature is reported."""
    module = tmp_path / "db.py"
    module.write_text("from orylunex.tasks.models import Task\nfrom orylunex import services\n")
    assert imported_units(module) - ALLOWED["core"] == {"tasks", "services"}


# Inside a package: the routes may use the reads (`queries`) and the
# writes (`service`); a read module never reaches for the writes; a repository reaches for neither. These hold for
# the modules of every package, not just one's own.
FORBIDDEN_LAYERS = {
    "queries": {"service"},
    "repository": {"service", "queries"},
}


def imported_layers(path: Path) -> set[str]:
    """The last part of every orylunex module `path` imports (e.g. `service` for orylunex.tasks.service)."""
    layers = set()
    for node in ast.walk(ast.parse(path.read_text())):
        if isinstance(node, ast.Import):
            modules = [a.name for a in node.names]
        elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            modules = [node.module]
        else:
            continue
        layers |= {m.split(".")[-1] for m in modules if m.startswith("orylunex.")}
    return layers


@pytest.mark.parametrize(
    "path",
    [p for p in package_modules() if p.stem in FORBIDDEN_LAYERS],
    ids=lambda p: f"{p.parent.name}/{p.name}",
)
def test_reads_and_repositories_do_not_import_the_writes(path):
    forbidden = imported_layers(path) & FORBIDDEN_LAYERS[path.stem]
    assert not forbidden, f"{path.parent.name}/{path.name} must not import {sorted(forbidden)}"


def test_layer_rules_reject_a_forbidden_import(tmp_path):
    """The check itself works: a query module importing a service, and a repository importing a query module."""
    module = tmp_path / "queries.py"
    module.write_text("from orylunex.tasks.service import TaskService\nfrom orylunex.tasks.models import Task\n")
    assert imported_layers(module) & FORBIDDEN_LAYERS["queries"] == {"service"}
    module.write_text("import orylunex.timeline.queries\n")
    assert imported_layers(module) & FORBIDDEN_LAYERS["repository"] == {"queries"}


def connect_calls(path: Path) -> int:
    """Calls of `sqlite3.connect` (or of `connect` imported from sqlite3) in a module."""
    tree = ast.parse(path.read_text())
    imported = any(
        isinstance(n, ast.ImportFrom) and n.module == "sqlite3" and any(a.name == "connect" for a in n.names)
        for n in ast.walk(tree)
    )
    calls = 0
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            f = node.func
            if (
                (isinstance(f, ast.Attribute) and f.attr == "connect" and isinstance(f.value, ast.Name))
                and (f.value.id == "sqlite3")
            ) or (imported and isinstance(f, ast.Name) and f.id == "connect"):
                calls += 1
    return calls


def test_only_core_db_opens_sqlite_connections():
    """The settings of every connection are set in one place."""
    opening = {str(p.relative_to(SRC)) for p in SRC.rglob("*.py") if "static" not in p.parts and connect_calls(p)}
    assert opening == {"core/db.py"}


def test_the_connect_check_finds_a_call(tmp_path):
    module = tmp_path / "m.py"
    module.write_text("import sqlite3\nfrom sqlite3 import connect\nsqlite3.connect('a')\nconnect('b')\n")
    assert connect_calls(module) == 2


HTTP_ANSWERS = {"HTTPException", "StarletteHTTPException", "JSONResponse", "refused"}
# The functions of routes that may answer an error themselves: what they refuse is the HTTP request, not the change.
OWN_ANSWERS = {("attachments/api.py", "upload_attachment"): "the framing of a multipart body, before there is a file"}


def error_answers(path: Path) -> set[str]:
    """The functions of a module that build an HTTP error or a JSON response themselves ("" for the module's body)."""
    found = set()

    def visit(node: ast.AST, function: str) -> None:
        if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef):
            function = node.name
        if isinstance(node, ast.Call):
            name = node.func.attr if isinstance(node.func, ast.Attribute) else getattr(node.func, "id", "")
            if name in HTTP_ANSWERS:
                found.add(function)
        for child in ast.iter_child_nodes(node):
            visit(child, function)

    visit(ast.parse(path.read_text()), "")
    return found


def test_routes_refuse_with_domain_errors_only():
    """A domain error knows its status and code, and one handler answers it: a route that builds its own answer to an
    error is a second mapping."""
    modules = [p for p in package_modules() if p.name.endswith("api.py")]
    assert len(modules) > 10
    assert {(f"{p.parent.name}/{p.name}", f) for p in modules for f in error_answers(p)} == set(OWN_ANSWERS)


def test_the_check_of_routes_finds_an_answer_built_there(tmp_path):
    module = tmp_path / "api.py"
    module.write_text(
        "def router():\n    async def one():\n        raise HTTPException(404)\n"
        "    def two():\n        return responses.JSONResponse({}, 409)\n"
        "    def three():\n        raise NotFoundError('x')\n"
    )
    assert error_answers(module) == {"one", "two"}


# The tools of the assistant reach the data through assistant.access only (MemberView, MemberWrites), which keeps
# every read and write to the agent's projects: never through the
# services or the repositories of the features.
TOOL_MODULES = ("reads", "ready", "writes", "team", "files", "proposals")


@pytest.mark.parametrize("name", TOOL_MODULES)
def test_the_tools_of_the_assistant_reach_the_data_through_its_access_only(name):
    path = SRC / "assistant" / f"{name}.py"
    modules = set()
    for node in ast.walk(ast.parse(path.read_text())):
        if isinstance(node, ast.Import):
            modules |= {a.name for a in node.names}
        elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            modules.add(node.module)
    forbidden = {
        m
        for m in modules
        if m.startswith("orylunex.")
        and not m.startswith("orylunex.assistant.")
        and m.split(".")[-1] in ("service", "repository", "queries", "shift")
    }
    assert not forbidden, f"assistant/{name}.py must not import {sorted(forbidden)}"


def test_the_access_modules_are_checked():
    assert {p.name for p in package_modules() if p.parent.name == "access"} >= {"refs.py", "egress.py", "view.py"}


# "Waits for the owner" and "waits for the PM" are one SQL condition each (core/waiting.py): a repository method that
# reads which questions wait uses one of them, or the web UI, the limits and the agents disagree.
# The exceptions read the questions of either recipient, on purpose.
EITHER_RECIPIENT = {
    ("questions", "waiting_of_task"): "the task's page lists every waiting question, whoever it waits for",
    ("questions", "count_unanswered_of"): "an asker's own limit counts its questions to either recipient",
    ("team", "asked_waiting"): "team_status counts a member's waiting questions to either recipient",
    ("team", "can_act"): "a task waits on its assignee's own question, whoever it waits for",
    ("team/ready", "_waits"): "a task waits on its assignee's own question, whoever it waits for",
    ("team/ready", "handover"): "a milestone waits on its PM's own question, whoever it waits for",
}


def waiting_readers(package: str) -> dict[str, str]:
    """The functions of `package`'s repository (or of the module `package/module`) that read or count unanswered
    questions, with their source."""
    path = SRC / (f"{package}.py" if "/" in package else f"{package}/repository.py")
    text = path.read_text()
    found = {}
    for node in ast.walk(ast.parse(text)):
        if isinstance(node, ast.FunctionDef):
            source = ast.get_source_segment(text, node) or ""
            reads = "SELECT" in source or "_select(" in source
            if reads and ("answer IS NULL" in source or "_condition(before" in source):
                found[node.name] = source
    return found


@pytest.mark.parametrize("package", ["questions", "team", "team/ready"])
def test_every_read_of_waiting_questions_uses_one_condition(package):
    readers = waiting_readers(package)
    assert readers
    assert {n for p, n in EITHER_RECIPIENT if p == package} <= set(readers), "an exception names no such method"
    for name, source in readers.items():
        if (package, name) in EITHER_RECIPIENT:
            continue
        assert "owner_condition(" in source or "pm_condition(" in source or "_for_pm(" in source, (
            f"{package}: {name} must use owner_condition or pm_condition (core/waiting.py)"
        )


def versioned_types(path: Path) -> set[str]:
    """The classes of a module that have a `version` field: what a version conflict can be about."""
    return {
        node.name
        for node in ast.parse(path.read_text()).body
        if isinstance(node, ast.ClassDef)
        and any(isinstance(f, ast.AnnAssign) and getattr(f.target, "id", "") == "version" for f in node.body)
    }


def registered_types(path: Path) -> set[str]:
    """The types whose serializers a module gives to its Guard."""
    return {
        key.id
        for node in ast.walk(ast.parse(path.read_text()))
        if isinstance(node, ast.Call) and getattr(node.func, "id", "") == "Guard" and isinstance(node.args[0], ast.Dict)
        for key in node.args[0].keys
        if isinstance(key, ast.Name)
    }


def test_the_guard_can_show_every_type_that_has_a_version():
    """A conflict on a type nobody registered in app.py would fail the request (500) instead of answering 409."""
    versioned = {name for p in package_modules() if p.name == "models.py" for name in versioned_types(p)}
    assert versioned >= {"Task", "Project"}
    assert registered_types(SRC / "app.py") == versioned


def test_the_check_of_versioned_types_finds_one_not_registered(tmp_path):
    models, app = tmp_path / "models.py", tmp_path / "app.py"
    models.write_text(
        "class Task:\n    version: int = 1\nclass Note:\n    id: int\n    version: int\nclass Tag:\n    id: int\n"
    )
    app.write_text("guarded = Guard({Task: one})\n")
    assert versioned_types(models) - registered_types(app) == {"Note"}


STATUS_SETS = {frozenset({"open", "in_progress", "pending"}), frozenset({"done", "missed", "skipped"})}
# The schema is written out, as it is stored; a migration keeps the words of its day.
STATUS_SET_HOMES = {"core/status.py", "core/schema.py", "core/migrations.py", "core/team_migrations.py"}


def status_sets(path: Path) -> int:
    """How many times a module writes out the unfinished or the finished statuses: as strings, as TaskStatus members,
    or as an SQL list."""

    def word(node: ast.expr) -> object:
        if isinstance(node, ast.Attribute) and node.attr == "value":
            node = node.value
        if isinstance(node, ast.Attribute) and getattr(node.value, "id", "") == "TaskStatus":
            return node.attr.lower()
        return node.value if isinstance(node, ast.Constant) else None

    found = 0
    for node in ast.walk(ast.parse(path.read_text())):
        if isinstance(node, ast.Tuple | ast.List | ast.Set):
            found += frozenset(word(e) for e in node.elts) in STATUS_SETS
        elif isinstance(node, ast.Constant) and isinstance(node.value, str):
            lists = re.findall(r"\(\s*('\w+'(?:\s*,\s*'\w+')*)\s*\)", node.value)
            found += sum(frozenset(re.findall(r"\w+", words)) in STATUS_SETS for words in lists)
    return found


def test_which_statuses_are_finished_is_written_once():
    """What is overdue, blocks others or passes the Done gate follows from core/status.py: a copy elsewhere would miss
    a new status."""
    writing = {str(p.relative_to(SRC)) for p in SRC.rglob("*.py") if "static" not in p.parts and status_sets(p)}
    assert "core/status.py" in writing
    assert writing <= STATUS_SET_HOMES


def test_the_check_of_status_sets_finds_a_copy(tmp_path):
    module = tmp_path / "m.py"
    module.write_text(
        "A = ('pending', 'open', 'in_progress')\nB = {TaskStatus.DONE.value, TaskStatus.MISSED, 'skipped'}\n"
        "C = f\"{x} status IN ('open', 'in_progress', 'pending')\"\n"
        "D = ('open', 'in_progress')\nE = \"status IN ('open', 'in_progress', 'pending', 'done')\"\n"
    )
    assert status_sets(module) == 3


def test_the_daily_change_count_is_taken_by_the_toolbox_only():
    """The toolbox takes the count after each tool, in its transaction; the gateway makes the ledger. No tool, view or
    write path may spend it or skip it."""
    takers = set()
    for path in package_modules():
        text = path.read_text()
        if "ChangeLedger" in text or (".take(" in text and "ledger" in text):
            takers.add(f"{path.parent.name}/{path.name}")
    assert takers == {"assistant/ledger.py", "assistant/toolbox.py", "assistant/gateway.py"}


@pytest.mark.parametrize("model", [Task, Schedule, Project])
def test_what_the_lists_return_cannot_be_changed_in_place(model):
    """The reads of the screens return the objects the writes use: a change makes a new one."""
    assert model.__dataclass_params__.frozen
