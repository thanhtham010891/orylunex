"""A project as `/agent/ready` tells it, without a server; and git for the tests."""

import subprocess

STEERING = "CLAUDE.md"
PM, DEV, LEAD, TESTER = "act_pm000000", "act_dev00000", "act_lead0000", "act_test0000"
NEXT = {"To do": "Review", "In progress": "Review", "Review": "Testing", "Testing": "Ready to merge"}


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
    def __init__(self, team, milestones):
        self.team = team
        self.does = {a.does: a.id for a in team.agents}
        self.numbers = {a.id: n for n, a in enumerate(team.agents, 1)}
        self.tasks, self.event = {}, 100
        self.milestones = list(milestones)
        self.approved: set[int] = set()
        self.next = NEXT
        self.statuses = ["To do", "In progress", "Review", "Testing", "Ready to merge", "Ready for acceptance"]
        self.paused, self.hidden = False, set()
        self.pm = {"turn": 1, "activity": 1, "brief": "b", "handover": [], "held": 0}
        for milestone, tasks in milestones.items():
            for task in tasks:
                self.add(task, milestone, "To do", self.does["develop"])

    def add(self, task, milestone, status, agent):
        self.event += 1
        self.tasks[task] = {
            "id": task,
            "milestone": milestone,
            "status_name": status,
            "agent": agent,
            "turn": self.event,
            "waits": None,
        }

    def move(self, task, status, agent):
        self.event += 1
        self.tasks[task] |= {"status_name": status, "agent": agent, "turn": self.event}

    def comment(self, task):
        self.event += 1
        self.tasks[task]["turn"] = self.event

    def finish(self, task):
        self.tasks.pop(task)

    def pass_on(self, task, *, back=False):
        """What a session that did its step does."""
        row = self.tasks.get(task)
        if row is None:
            return
        if back and row["status_name"] not in ("To do", "In progress"):
            self.move(task, "In progress", self.does["develop"])
        elif row["status_name"] in self.next:
            status = self.next[row["status_name"]]
            self.move(task, status, self.does["test" if status == "Testing" else "review"])
        else:
            self.move(task, "Ready for acceptance", self.does["plan"])
            self.pm["turn"] = self.event

    def pm_works(self):
        for task, row in list(self.tasks.items()):
            # Not one on hold: it may have come while this session, begun before, was still at work.
            if row["agent"] == self.does["plan"] and row["status_name"] == "Ready for acceptance":
                self.finish(task)
        self.milestones = [m for m in self.milestones if self.left(m)]  # approved at once

    def left(self, milestone):
        return [t for t in self.tasks.values() if t["milestone"] == milestone]

    def answers(self):
        def shown(row):
            keys = ("id", "status_name", "waits")
            return {k: row[k] for k in keys} | {"assignee": self.numbers[row["agent"]]}

        milestones = [
            {"id": m, "tasks": 1, "open": [shown(t) for t in self.tasks.values() if t["milestone"] == m]}
            for m in self.milestones
        ]
        loose = [shown(t) for t in self.tasks.values() if t["milestone"] is None]
        found = {}
        for agent in self.team.agents:
            mine = [t for t in self.tasks.values() if t["agent"] == agent.id and t["id"] not in self.hidden]
            found[agent.id] = {
                "cursor": str(self.event),
                "actor": self.numbers[agent.id],
                "paused": self.paused,
                "statuses": list(self.statuses),
                "milestones": milestones,
                "loose": loose,
                "loose_left_out": 0,
                "changes_left": 100,
                "tasks": []
                if agent.does == "plan"
                else [
                    {k: t[k] for k in ("id", "status_name", "milestone", "turn")} | {"priority": "high"} for t in mine
                ],
            }
            if agent.does == "plan":
                found[agent.id]["pm"] = self.pm | {"handover": [m for m in self.milestones if not self.left(m)]}
        return found
