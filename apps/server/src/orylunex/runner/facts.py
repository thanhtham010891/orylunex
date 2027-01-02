"""What the runner tells a session of this machine and its branches, beside the text of Orylunex: facts it could not
know, and only those true for it. Ids, commits, names of branches and files, and why a task is stuck."""

from typing import Any

from orylunex.runner.choose import open_tasks, stuck_tasks
from orylunex.runner.commits import milestone_branch, task_branch
from orylunex.runner.git import Repo
from orylunex.runner.places import Place
from orylunex.runner.state import State
from orylunex.runner.team import Team

MOST_FILES = 20
MOST_OF_A_REASON = 300
EMPTY = "Folders that are empty here, as they are submodules, whose files nobody of the team has"


def _files(names: list[str]) -> str:
    more = f" and {len(names) - MOST_FILES} more" if len(names) > MOST_FILES else ""
    return ", ".join(n if n.isprintable() else ascii(n) for n in names[:MOST_FILES]) + more


def _apart(kept: dict[str, Any]) -> str:
    return f"{kept['commit']} (of {kept['of']}), in conflict in {_files(kept['files'])}"


def of_work(repo: Repo, team: Team, state: State, place: Place, task_id: int, milestone: int | None) -> dict[str, str]:
    lacks = repo.count(place.home, place.commit)
    home = team.base_branch if milestone is None else milestone_branch(milestone)
    into = f"{home}, at {place.home}" + f", which has {lacks} commits your branch lacks" * bool(lacks)
    if milestone is None:
        into = f"none: the task belongs to no milestone, so its code would not be merged. It began at {into}"
    apart = [_apart(a) for a in state.apart.values() if a["milestone"] == milestone]
    facts = {
        "Your folder": str(place.tree.path),
        "Your branch": f"{place.branch}, at {place.commit}. What is not committed there does not exist for whoever"
        " comes next",
        "The milestone's branch, which your work goes into": into,
        "What that branch could not take in": "; ".join(apart),
        "The owner refused, so do without and commit that": "; ".join(place.refused),
        EMPTY: _files(sorted(repo.repositories(place.commit))),
    }
    if lacks:
        facts["The last merge of your branch met conflicts in"] = _files(state.task(task_id).conflict)
    if team.setup:
        facts["A package you add to a manifest"] = "is installed once your session ends, and you go on: you cannot"
        facts["A package you add to a manifest"] += " install it yourself"
    return facts


def of_lead(repo: Repo, team: Team, state: State, place: Place, view: dict[str, Any]) -> dict[str, str]:
    waiting = []
    for task_id, row in sorted(open_tasks(view).items()):
        tip = repo.commit_of(task_branch(task_id))
        if row["assignee"] == view["actor"] and row["waits"] is None and tip is not None:
            waiting.append(f"task {task_id}: {task_branch(task_id)} at {tip}{_goes_into(repo, state, task_id)}")
    stuck = [f"task {i}: {_in_words(s)}" for i, s in sorted(stuck_tasks(state).items())]
    branches = [f"{b} at {c}" for m in state.order if (c := repo.commit_of(b := milestone_branch(m)))]
    apart = [f"{milestone_branch(a['milestone'])}: {_apart(a)}" for a in state.apart.values()]
    return {
        "The commit you are at": place.commit,
        EMPTY: _files(sorted(repo.repositories(place.commit))),
        f"The branches of the milestones, beside {team.base_branch}": ", ".join(branches),
        "The branches of the tasks you have, to read with `git diff <into>...<branch>`": "; ".join(waiting),
        "Tasks that are stuck; another assignee or status frees one": "; ".join(stuck),
        "Branches that could not take in what they go on from, until a task merges it into its own": "; ".join(apart),
    }


def _goes_into(repo: Repo, state: State, task_id: int) -> str:
    milestone = state.tasks[task_id].milestone if task_id in state.tasks else None
    tip = None if milestone is None else repo.commit_of(milestone_branch(milestone))
    return f", to go into {milestone_branch(milestone)} at {tip}" if milestone is not None and tip else ""


def _in_words(stuck: dict[str, Any]) -> str:
    reason = " ".join(str(stuck["reason"]).split())[:MOST_OF_A_REASON]
    if said := " ".join(str(stuck.get("said", "")).split())[-MOST_OF_A_REASON:]:
        reason += f", and printed at its end: {said}"
    return f"{reason} (only a person frees it now)" if stuck["only_person"] else reason
