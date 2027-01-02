"""The pages of the wikis are rows of `tasks`, and no work. Every SQL text that reads the table either names the status
only pages have, to leave them out or to ask for them, or is on the list below, with why no page gets through it."""

import ast
import re
from pathlib import Path

SRC = Path(__file__).parents[1] / "src" / "orylunex"
READS = re.compile(r"\b(?:FROM|JOIN)\s+tasks\b")
NAMES_PAGES = re.compile(r"\bNO_PAGE\b|\bPAGE_STATUS\b|status = 'none'|\bwiki_pages\b|\bNOT_OF_A_PAGE\b")
# The schema, and what a migration did in its day.
NOT_READ = {"core/schema.py", "core/migrations.py", "core/team_migrations.py"}

REVIEWED = {
    "asks for a status or a type only work has": {
        "actors/repository.py:unfinished_tasks",
        "tasks/repository.py:unfinished_of",
        "tasks/whose.py:put_aside",
        "team/ready.py:_MILESTONES",
        "team/ready.py:finished",
        "team/ready.py:loose",
        "team/ready.py:tasks",
        "team/ready.py:unassigned",
        "team/repository.py:actionable_counts",
        "team/repository.py:can_act",
    },
    "asks for a task somebody has, or had: a page is nobody's": {
        "team/repository.py:bouncing",
        "team/repository.py:stale",
        "team/repository.py:work",
        "team/repository.py:working_on",
    },
    "asks for a status of a project, which no page has": {
        "projects/repository.py:status_usage",
        "projects/repository.py:task_ids_in_status",
    },
    "goes through the links between tasks, and no page has any": {
        "dependencies/repository.py:active_edges",
        "dependencies/repository.py:active_edges_of",
        "dependencies/repository.py:blocker_counts",
        "dependencies/repository.py:blockers",
        "dependencies/repository.py:count_blockers",
        "dependencies/repository.py:count_dependents",
        "dependencies/repository.py:count_dependents_within",
        "dependencies/repository.py:dependents",
        "dependencies/repository.py:newest_dependents",
        "dependencies/repository.py:newest_dependents_within",
        "dependencies/repository.py:outside_counts",
        "dependencies/repository.py:reaches_within",
        "proposals/repository.py:held_open",
        "proposals/repository.py:homes",
        "proposals/repository.py:mergeable",
        "proposals/repository.py:milestone_projects",
        "team/ready.py:_FOR_AGENTS",
        "team/ready.py:_WAY",
        "team/ready.py:_behind",
        "team/ready.py:_blocked",
        "team/ready.py:handover",
        "team/ready.py:held",
        "team/ready.py:milestones",
        "team/repository.py:blocked",
        "timeline/repository.py:_walk",
        "timeline/repository.py:followers",
        "timeline/repository.py:followers_elsewhere",
    },
    "goes through questions, sessions or the code of tasks, and no page has any": {
        "actors/repository.py:escalate_questions_to",
        "proposals/repository.py:unreported",
        "questions/repository.py:JOINED",
        "questions/repository.py:count_for_owner",
        "questions/repository.py:count_for_pm",
        "questions/repository.py:count_of_asker",
        "questions/repository.py:count_unanswered_of",
        "questions/repository.py:count_waiting",
        "questions/repository.py:waiting_by_project",
        "questions/repository.py:waits_for_pm",
        "questions/repository.py:where",
        "team/repository.py:asked_waiting",
        "team/repository.py:pm_waiting",
        "team/repository.py:waiting_questions",
        "team/sessions.py:shown",
        "team/sessions.py:stuck",
    },
    "reads the runs of a schedule": {
        "schedules/repository.py:_contents_of",
        "schedules/repository.py:days_ahead",
        "schedules/repository.py:delete_trashed",
        "schedules/repository.py:last_run",
        "schedules/repository.py:last_run_no",
        "schedules/repository.py:latest_run",
        "schedules/repository.py:open_run_ids",
        "schedules/repository.py:run_count",
        "schedules/repository.py:run_ref_count",
        "schedules/repository.py:run_refs",
        "schedules/repository.py:run_summaries",
        "schedules/repository.py:run_timezones",
        "schedules/repository.py:runs",
    },
    "is built from a condition that leaves the pages out (_where, IN_TRASH)": {
        "tasks/repository.py:count",
        "tasks/repository.py:query",
        "tasks/repository.py:trash_count",
    },
    "is given the numbers of tasks": {
        "ordering/repository.py:place",
        "tasks/repository.py:delete",
        "tasks/whose.py:left_by_agents",
        "team/repository.py:named",
    },
    "is for a page as for a task": {
        "attachments/repository.py:places",
        "comments/repository.py:_MENTIONS",
        "comments/repository.py:add",
        "contents/repository.py:remove_unreferenced",
        "mentions/repository.py:_PAGE",
        "mentions/repository.py:_TEXT_OF",
        "tasks/whose.py:called",
        # The reasons to wake an agent: of a page, only a comment that calls the PM is one.
        "team/repository.py:_OF_EVENTS",
    },
    "gives the titles of events that were chosen without those of pages": {"team/repository.py:last_events"},
    "only looks for a free place, and a page takes none": {"core/placing.py:top_position"},
}


def readers(path: Path) -> dict[str, bool]:
    """{the function, or the constant, that holds SQL which reads `tasks`: whether it names the pages}."""
    source = path.read_text()
    found: dict[str, bool] = {}

    def visit(node: ast.AST, inside: str) -> None:
        for child in ast.iter_child_nodes(node):
            if isinstance(child, ast.ClassDef):
                visit(child, inside)
            elif isinstance(child, ast.FunctionDef | ast.AsyncFunctionDef | ast.Assign | ast.AnnAssign):
                text = ast.get_source_segment(source, child) or ""
                if isinstance(child, ast.FunctionDef | ast.AsyncFunctionDef):
                    name = child.name
                    body = child.body[1:] if ast.get_docstring(child) else child.body
                    text = "\n".join(ast.get_source_segment(source, n) or "" for n in body)
                else:
                    target = child.targets[0] if isinstance(child, ast.Assign) else child.target
                    name = ast.unparse(target)
                if READS.search(re.sub(r'"\s*\n\s*f?"', "", text)):
                    found[name] = bool(NAMES_PAGES.search(text))

    visit(ast.parse(source), "")
    return found


def unchecked() -> set[str]:
    return {
        f"{path.relative_to(SRC).as_posix()}:{name}"
        for path in SRC.rglob("*.py")
        if "static" not in path.parts and path.relative_to(SRC).as_posix() not in NOT_READ
        for name, names_pages in readers(path).items()
        if not names_pages
    }


def test_every_read_of_tasks_leaves_out_the_pages_or_was_looked_at():
    reviewed = {name for names in REVIEWED.values() for name in names}
    found = unchecked()
    assert found - reviewed == set(), (
        "Leave the pages out (core/status.py: NO_PAGE), or say above why none gets through"
    )
    assert reviewed - found == set(), "These are gone, or name the pages now: take them off the list"


def test_the_check_finds_a_read_that_forgets_the_pages(tmp_path):
    module = tmp_path / "m.py"
    module.write_text(
        'ALL = (\n    "SELECT COUNT(*) FROM"\n    " tasks"\n)\n'
        'class R:\n    def one(self):\n        """Reads FROM tasks."""\n'
        '        return q("SELECT 1 FROM tasks t WHERE t.id = ?")\n'
        '    def two(self):\n        return q(f"SELECT 1 FROM tasks WHERE status {NO_PAGE}")\n'
        '    def three(self):\n        """Nothing read FROM tasks."""\n        return 1\n'
    )
    assert readers(module) == {"ALL": False, "one": False, "two": True}
