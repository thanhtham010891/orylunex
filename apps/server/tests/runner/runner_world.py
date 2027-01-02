"""A project as `/agent/ready` tells it, without a server; and git for the tests."""

import subprocess

STEERING = "CLAUDE.md"
PM, DEV, REVIEWER = "act_pm000000", "act_dev00000", "act_rev00000"
PERSON = "a person"
NUMBERS = {PM: 1, DEV: 2, REVIEWER: 3, PERSON: 9}
TODO, DOING, REVIEW, ACCEPTANCE = "To do", "In progress", "Review", "Acceptance"


def git(folder, *args):
    done = subprocess.run(
        ["git", "-c", "user.name=O", "-c", "user.email=o@example.com", *args],
        cwd=folder,
        capture_output=True,
        text=True,
        check=True,
    )
    return done.stdout.strip()


def commit(folder, name, text, message="work"):
    path = folder / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    git(folder, "add", "-f", name)
    git(folder, "commit", "-q", "-m", message)
    return git(folder, "rev-parse", "HEAD")


class World:
    """A lead, a coder and a reviewer: the first hands to the second, who hands to the lead, who closes the task;
    a closing waits for its merge when the task has code. Refusals are those of the server."""

    def __init__(self, team, milestones):
        self.team = team
        self.mates = {DEV: ["dev", "sonnet"], REVIEWER: ["reviewer", "sonnet"]}
        self.next = {TODO: (REVIEW, REVIEWER), DOING: (REVIEW, REVIEWER), REVIEW: (ACCEPTANCE, PM)}
        self.tasks, self.event = {}, 100
        self.milestones = list(milestones)
        self.paused, self.hidden = False, set()
        self.pm = {"turn": 1, "activity": 1, "brief": "b", "held": 0}
        self.decided, self.proposals, self.waits_person = 0, 0, 0
        self.closing = {}  # by task: its proposal, and the commit that is to be merged
        self.codes, self.unreported = {}, set()
        self.given_back, self.finished, self.failed = [], [], set()
        self.waits, self.approved = set(), []  # milestones a person has to approve first; and those that are
        for milestone, tasks in milestones.items():
            for task in tasks:
                self.add(task, milestone, TODO, DEV)

    def add(self, task, milestone, status, agent):
        self.event += 1
        row = {"id": task, "milestone": milestone, "status_name": status, "agent": agent}
        self.tasks[task] = row | {"turn": self.event, "person": 0, "waits": None}

    def move(self, task, status, agent):
        self.event += 1
        self.tasks[task] |= {"status_name": status, "agent": agent, "turn": self.event}
        if agent == PM:
            self.pm["turn"] = self.event

    def comment(self, task):
        """By a person."""
        self.event += 1
        self.tasks[task] |= {"turn": self.event, "person": self.event}

    def finish(self, task):
        self.finished.append(task)
        self.tasks.pop(task)
        self.closing.pop(task, None)
        self.unreported.discard(task)

    def pass_on(self, task, *, back=False):
        """What a session that did its part does."""
        row = self.tasks.get(task)
        if row is None or row["agent"] == PM:
            return
        if back and row["status_name"] == REVIEW:
            self.move(task, DOING, DEV)
        else:
            self.move(task, *self.next[row["status_name"]])

    def pm_works(self):
        for task, row in list(self.tasks.items()):
            if row["agent"] != PM or row["status_name"] != ACCEPTANCE or task in self.closing:
                continue
            if task in self.failed:  # its merge: back to who can settle it
                self.failed.discard(task)
                self.move(task, DOING, DEV)
            elif task not in self.unreported:  # Orylunex refuses it before
                self.close(task)
        for milestone in [m for m in self.milestones if not self.left(m) and m not in self.waits]:
            self.approve(milestone)

    def approve(self, milestone):
        self.milestones.remove(milestone)
        self.approved.append(milestone)

    def close(self, task):
        """By the lead: at once without code, else once it is merged."""
        self.proposals += 1
        self.closing[task] = [self.proposals, None if task in self.unreported else self.codes.get(task)]
        self._settle(task)

    def _settle(self, task):
        if task in self.closing and task not in self.unreported:
            if self.codes.get(task) is None:
                self.finish(task)
            else:
                self.closing[task][1] = self.closing[task][1] or self.codes[task]

    def report(self, task, commit):
        self.unreported.discard(task)
        self.codes[task] = commit
        if task in self.closing and self.closing[task][1] not in (None, commit):  # not what was proposed
            del self.closing[task]
            self.decided += 1
        self._settle(task)

    def end_merge(self, proposal, **how):
        task = next((t for t, (p, _) in self.closing.items() if p == proposal), None)
        if task is None:
            return {"state": "sent_back", "reason": "Not this way"}
        if "commit" in how:
            self.finish(task)
            return {"state": "applied"}
        del self.closing[task]
        self.decided += 1
        self.failed.add(task)
        self.given_back.append((task, how))
        return {"state": "void", "reason": "its merge failed"}

    def left(self, milestone):
        return [t for t in self.tasks.values() if t["milestone"] == milestone]

    def view(self):
        def shown(row):
            keys = ("id", "status_name", "waits", "person")
            return {k: row[k] for k in keys} | {
                "assignee": NUMBERS.get(row["agent"]),
                "persons": row["agent"] == PERSON,
            }

        def mine(agent):
            found = [t for t in self.tasks.values() if t["agent"] == agent and t["id"] not in self.hidden]
            keys = ("id", "status_name", "milestone", "turn")
            return [{k: t[k] for k in keys} | {"priority": "high"} for t in found if t["waits"] is None]

        later = {*self.closing, *self.unreported}
        held = self.pm["held"] + sum(t["agent"] == PM and t["id"] not in later for t in self.tasks.values())
        agreed = [(t, p, c) for t, (p, c) in self.closing.items() if c and t not in self.unreported]
        return {
            "cursor": str(self.event),
            "actor": NUMBERS[PM],
            "name": "pm.web",
            "finished": list(self.approved),
            "paused": self.paused,
            "statuses": [DOING, REVIEW, ACCEPTANCE],
            "milestones": [{"id": m, "tasks": 1, "open": [shown(t) for t in self.left(m)]} for m in self.milestones],
            "loose": [shown(t) for t in self.left(None)],
            "loose_left_out": 0,
            "changes_left": 100,
            "tasks": [],
            "pm": self.pm | {"held": held, "handover": [m for m in self.milestones if not self.left(m)]},
            "team": {
                "decided": self.decided,
                "waits_person": self.waits_person,
                "waits_to_end": sorted(self.closing),
                "unreported": sorted(self.unreported),
                "merges": [
                    {"proposal": p, "task": t, "commit": c, "milestone": self.tasks[t]["milestone"]}
                    for t, p, c in agreed
                ],
                "teammates": [
                    {"id": NUMBERS[a], "agent": a, "name": name, "model": model, "tasks": mine(a)}
                    for a, (name, model) in self.mates.items()
                ],
            },
        }
