"""What starts, by tables; then a whole project worked through with random faults."""

import json
import random
from dataclasses import asdict

import pytest
from runner_world import DEV, DOING, PERSON, PM, REVIEW, REVIEWER, TODO, World

from orylunex.runner.choose import (
    LEAD,
    WORK,
    Running,
    Start,
    begin,
    begun_open,
    candidates,
    choose,
    current_milestones,
    for_people,
    observe,
    settle,
    stick,
    worn_out,
)
from orylunex.runner.quota import Allowance
from orylunex.runner.state import Last, OldStateError, State, Store, TaskState, decode

FREE = Allowance()
THE_LEAD = Start(PM, LEAD)


@pytest.fixture
def world(make_team):
    return World(make_team(), {40: [1, 2], 41: [3]})


def starts(world, state, running=(), may=FREE, now=0.0, **more):
    observe(state, world.view())
    return choose(state, world.team, world.view(), list(running), may, now, **more)


def names(found):
    who = {PM: "lead", DEV: "dev", REVIEWER: "reviewer"}
    return [(who[s.agent], s.task) for s in found]


def run(world, state, task, end, *, hand_over=True, now=0.0, tip=""):
    start = next(s for s in starts(world, state, now=now) if s.task == task)
    begin(state, start, world.view(), now)
    if hand_over:
        world.pass_on(task)
    return settle(state, world.team, start, end, world.view(), now, tip)


def lead_ran(state, world, now=0.0, end="ok"):
    begin(state, THE_LEAD, world.view(), now)
    return settle(state, world.team, THE_LEAD, end, world.view(), now)


def lead_starts(world, state, now=1.0):
    return None in [s.task for s in starts(world, state, now=now)]


def tasks_of(found):
    return [s.task for s in found if s.task is not None]


def test_the_lead_and_new_work_of_the_first_milestone_only(world):
    assert names(starts(world, State())) == [("lead", None), ("dev", 1), ("dev", 2)]


def test_finishing_comes_before_starting(world):
    world.add(4, 40, REVIEW, REVIEWER)
    world.add(5, 40, DOING, DEV)
    state = State(tasks={4: TaskState(log=[{}]), 5: TaskState(log=[{}])})
    found = candidates(state, world.view(), 0)
    assert names(s for _, s in found) == [("reviewer", 4), ("dev", 5), ("dev", 1), ("dev", 2)]


def test_the_next_milestone_starts_when_the_first_is_finished(world):
    state = State()
    world.finish(1)
    assert 3 not in tasks_of(starts(world, state))
    world.finish(2)
    assert 3 in tasks_of(starts(world, state))


def test_the_next_milestone_starts_when_only_people_have_something_left_in_the_first(world):
    state = State()
    world.finish(1)
    world.move(2, TODO, PERSON)
    assert tasks_of(starts(world, state)) == [3]
    world.move(2, TODO, DEV)
    assert tasks_of(starts(world, State())) == [2]


def test_milestones_that_only_people_bring_further_take_no_place(make_team):
    world = World(make_team(), {40: [1, 2], 41: [3], 42: [4], 43: [5]})
    world.move(1, TODO, PERSON), world.move(3, TODO, PERSON)
    assert tasks_of(starts(world, State())) == [2]
    world.tasks[2]["waits"] = "blocker"
    assert tasks_of(starts(world, State())) == []
    world.tasks[2]["waits"] = "person"  # it waits for the person's task
    assert tasks_of(starts(world, State())) == [4]
    world.finish(4)
    assert tasks_of(starts(world, State())) == [5]


def test_an_orylunex_that_does_not_say_whose_the_tasks_are_stops_nothing(world):
    view = world.view()
    for task in view["milestones"][0]["open"]:
        del task["persons"]
    assert current_milestones(State(), view) == [40]


def test_the_third_milestone_waits_until_the_first_is_approved(make_team):
    world, state = World(make_team(), {40: [1], 41: [2], 42: [3]}), State(order=[40, 41])
    world.finish(1), world.finish(2)
    assert 3 not in tasks_of(starts(world, state))
    world.milestones.remove(40)
    assert next(s for s in starts(world, state) if s.task == 3).milestone == 42


def test_a_moved_due_date_changes_no_milestone_that_has_a_branch(world):
    state = State(order=[40, 41])
    world.add(9, 42, TODO, DEV)
    world.milestones = [42, 41, 40]
    assert tasks_of(starts(world, state)) == [1, 2, 3]


def test_a_milestone_sent_back_goes_first_and_stops_no_other(world):
    state = State(order=[40, 41])
    world.finish(1), world.finish(2)
    world.add(8, 40, TODO, DEV)
    assert tasks_of(starts(world, state)) == [8, 3]


def test_a_task_without_a_milestone_goes_into_none(world):
    world.add(9, None, TODO, DEV)
    assert tasks_of(starts(world, State(), [Running(PM, None)])) == [1, 2, 9]
    assert next(s for s in starts(world, State()) if s.task == 9).milestone is None


def test_a_teammate_works_on_several_tasks_but_never_twice_on_one(world):
    assert tasks_of(starts(world, State(), [Running(DEV, 1)])) == [2]
    assert tasks_of(starts(world, State(), held={1})) == [2]
    assert tasks_of(starts(world, State(), aside={(DEV, 1)})) == [2]


@pytest.mark.parametrize("model", [None, "gpt"])
def test_a_teammate_whose_model_is_unknown_here_gets_no_session(world, model):
    world.mates[DEV][1] = model
    assert tasks_of(starts(world, State())) == []


def test_a_paused_project_starts_nothing_and_nothing_comes_back(world):
    state = State()
    run(world, state, 1, "ok", hand_over=False)
    state.tasks[1].last[DEV].end = "done"
    world.paused = True
    world.hidden.add(1)
    assert starts(world, state) == []
    world.paused = False
    world.hidden.clear()
    assert 1 not in tasks_of(starts(world, state))


def test_errors_wait_then_stick(world):
    state = State()
    run(world, state, 1, "error", hand_over=False)
    assert 1 not in tasks_of(starts(world, state, now=59))
    run(world, state, 1, "error", hand_over=False, now=60)
    assert 1 not in tasks_of(starts(world, state, now=300))
    assert run(world, state, 1, "error", hand_over=False, now=361).startswith("stuck")


def test_a_cut_counts_against_nothing(world):
    state = State()
    for end in ("cut", "asked") * 15:
        assert run(world, state, 1, end, hand_over=False) == "goes on later"
    assert (state.tasks[1].runs, state.tasks[1].last[DEV].tries) == (0, 0)
    assert run(world, state, 1, "asked") == "handed over"


def test_a_run_whose_runner_was_killed_counts_against_nothing(world):
    state = State()
    run(world, state, 1, "ok")
    begin(state, next(s for s in starts(world, state) if s.task == 1), world.view(), 0)
    assert state.tasks[1].runs == 2
    text = json.dumps({"version": 2, **asdict(state)})
    assert decode(text).tasks[1].runs == 1


def test_work_sent_back_starts_again(world):
    state = State()
    assert run(world, state, 1, "ok") == "handed over"
    assert names(s for s in starts(world, state) if s.task == 1) == [("reviewer", 1)]
    begin(state, Start(REVIEWER, WORK, 1, world.tasks[1]["turn"], 40), world.view(), 0)
    world.move(1, DOING, DEV)
    assert names(s for s in starts(world, state) if s.task == 1) == [("dev", 1)]


def test_the_limits_of_sessions_and_of_begun_tasks(make_team):
    world = World(make_team(limits="sessions = 2\nunfinished_tasks = 1"), {40: [1, 2, 3]})
    assert names(starts(world, State())) == [("lead", None), ("dev", 1)]
    state = State(tasks={7: TaskState(log=[{}])})
    world.add(7, 40, REVIEW, REVIEWER)
    assert names(starts(world, state)) == [("lead", None), ("reviewer", 7)]
    world.tasks[7]["waits"] = "question"
    assert names(starts(world, state)) == [("lead", None), ("dev", 1)]


def test_what_holds_back_no_new_work(world):
    """What waits for a person: stuck, for its end, in nobody's or a person's hands."""
    world.move(1, DOING, DEV)
    state = State(tasks={1: TaskState(log=[{}])})
    assert begun_open(state, world.view()) == 1
    world.closing[1] = [1, "c"]
    assert begun_open(state, world.view()) == 0
    world.closing.clear()
    world.tasks[1]["agent"] = "a person"
    assert begun_open(state, world.view()) == 0
    world.tasks[1]["agent"] = DEV
    stick(state, world.view(), 1, 1, "you refused", "")
    assert begun_open(state, world.view()) == 0


def test_one_session_in_all_is_the_lead_first(world):
    may = Allowance(single=True)
    assert names(starts(world, State(), may=may)) == [("lead", None)]
    assert starts(world, State(), [Running(PM, None)], may) == []


@pytest.mark.parametrize("answers", [True, False])
def test_a_run_that_waits_for_its_packages_goes_on(world, answers):
    state = State()
    start = next(s for s in starts(world, state) if s.task == 1)
    begin(state, start, world.view(), 0)
    settle(state, world.team, start, "install", world.view() if answers else None, 0)
    assert state.tasks[1].last[DEV].install and state.tasks[1].runs == 0


def test_a_milestone_that_is_not_shown_yet_waits(make_team):
    """Orylunex shows the first ten: the work of the next is no work without a milestone."""
    world, state = World(make_team(), {m: [100 + m] for m in range(1, 12)}), State()
    view = world.view()
    view["milestones"] = view["milestones"][:10]
    assert 111 not in tasks_of(choose(state, world.team, view, [], FREE, 0)) and state.order == []


# ---------------- stuck ----------------


def test_a_run_without_a_hand_over_is_tried_once_more_then_stuck(world):
    state = State()
    assert run(world, state, 1, "ok", hand_over=False) == "stopped before handing over, once more"
    assert next(s for s in starts(world, state) if s.task == 1).again
    assert run(world, state, 1, "ok", hand_over=False).startswith("stuck")
    assert 1 not in tasks_of(starts(world, state))
    world.comment(1)
    assert 1 in tasks_of(starts(world, state))


def test_twenty_runs_are_the_most(world):
    state = State()
    state.task(1).runs = 19
    assert run(world, state, 1, "ok", hand_over=False).startswith("stuck: 20 runs")


def test_a_task_handed_round_for_ever_sticks(world):
    state = State()
    run(world, state, 1, "ok")
    state.tasks[1].runs = 20
    assert worn_out(state, world.team, world.view(), [1], lambda _: "t") == []  # not while a session is at work
    assert [s.task for s in worn_out(state, world.team, world.view(), [], lambda _: "t")] == [1]
    assert 1 not in tasks_of(starts(world, state))


def test_a_task_stuck_after_it_took_a_note_stays_stuck(world):
    state = State()
    run(world, state, 1, "ok", hand_over=False)
    start = next(s for s in starts(world, state) if s.task == 1)
    begin(state, start, world.view(), 0)
    world.comment(1)
    state.tasks[1].last[DEV].turn = world.tasks[1]["turn"]  # the session was given it
    assert settle(state, world.team, start, "ok", world.view(), 0).startswith("stuck")
    assert 1 not in tasks_of(starts(world, state)) and state.tasks[1].stuck


def test_a_stuck_task_wakes_the_lead_once_who_may_change_it(world):
    state = State()
    lead_ran(state, world)
    assert not lead_starts(world, state)
    stick(state, world.view(), 1, world.tasks[1]["turn"], "its session keeps failing", "tip")
    assert for_people(state) == [] and lead_starts(world, state)
    begin(state, THE_LEAD, world.view(), 0)
    assert for_people(state) == []  # the lead is still at work
    world.move(1, DOING, REVIEWER)  # it gives the task to another one
    settle(state, world.team, THE_LEAD, "ok", world.view(), 0)
    assert names(s for s in starts(world, state) if s.task == 1) == [("reviewer", 1)]
    # Stuck again where it was: the lead has nothing more to give, only a person frees it.
    stick(state, world.view(), 1, world.tasks[1]["turn"], "its session keeps failing", "tip")
    assert for_people(state) == [1] and for_people(state) == []
    assert not lead_starts(world, state)
    world.move(1, DOING, DEV)
    assert 1 not in tasks_of(starts(world, state))
    world.comment(1)
    assert 1 in tasks_of(starts(world, state)) and state.tasks[1].stuck_at is None


def test_a_stuck_task_whose_branch_went_on_is_the_leads_again(world):
    state = State()
    stick(state, world.view(), 1, 1, "x", "one")
    world.move(1, DOING, REVIEWER)
    observe(state, world.view())
    stick(state, world.view(), 1, 1, "x", "two")
    assert not state.tasks[1].stuck["only_person"]


def test_a_stuck_task_the_lead_left_so_is_for_people(world):
    state = State()
    stick(state, world.view(), 1, world.tasks[1]["turn"], "x", "")
    lead_ran(state, world)
    assert for_people(state) == [1]


def test_every_task_stuck_wakes_the_lead_and_then_nobody(world):
    state = State()
    lead_ran(state, world)
    for task in (1, 2):
        stick(state, world.view(), task, world.tasks[task]["turn"], "setup failed", "")
    assert names(starts(world, state)) == [("lead", None)]
    lead_ran(state, world)
    assert starts(world, state, now=5.0) == [] and for_people(state) == [1, 2]


def test_stuck_tasks_hold_no_new_one(make_team):
    world, state = World(make_team(), {40: list(range(1, 9))}), State(order=[40])
    for task in range(1, 6):
        state.tasks[task] = TaskState(milestone=40, runs=2, last={DEV: Last(100 + task, "done")})
        stick(state, world.view(), task, 100 + task, "you refused", "")
    assert 6 in tasks_of(starts(world, state))


# ---------------- the lead ----------------


def test_the_lead_starts_for_something_new_only(world):
    state = State()

    def go(now, end="ok"):
        due = lead_starts(world, state, now)
        if due:
            lead_ran(state, world, now, end)
        return due

    assert go(0)
    assert not go(10)
    world.pm["held"] = 1
    assert go(20) and not go(30)
    world.pm["held"] = 0
    world.pm["turn"] += 1
    assert go(40, "cut") and go(50)
    world.pm["activity"] += 1
    assert not go(60) and go(4000) and not go(9000)
    world.pm["activity"] += 1
    assert go(13000)
    world.pm["held"] = 1  # a task that nobody has: not one its last session saw
    assert go(13010) and not go(13020)


def test_an_approved_plan_wakes_the_lead(world):
    """A decision is on no task: nothing else of the answer says so."""
    state = State()
    lead_ran(state, world)
    assert not lead_starts(world, state)
    world.decided = 7
    assert lead_starts(world, state)
    lead_ran(state, world)
    assert not lead_starts(world, state)


def test_a_lead_that_answers_nothing_is_started_once_more_then_told(world):
    state = State()
    world.pm["held"] = 2
    assert lead_ran(state, world) == "ended"
    assert next(s for s in starts(world, state) if s.task is None).again
    assert lead_ran(state, world) == "stuck: 2 things still wait for it"
    assert not lead_starts(world, state, 1e5)
    world.pm["turn"] += 1
    assert lead_starts(world, state)


def test_a_lead_that_fails_is_tried_for_ever_and_later_each_time(world):
    state, now, waits = State(), 0.0, []
    for _ in range(5):
        lead_ran(state, world, now, "error")
        waits.append(state.lead.after - now)
        assert not lead_starts(world, state, state.lead.after - 1)
        now = state.lead.after
        assert lead_starts(world, state, now)
    assert waits == [60, 300, 1800, 1800, 1800]


def test_a_branch_that_takes_nothing_in_wakes_the_lead_once(world):
    state = State()
    lead_ran(state, world)
    state.apart["41:c"] = {"milestone": 41, "commit": "c", "of": "main", "files": ["a"], "told": False}
    assert lead_starts(world, state)
    lead_ran(state, world)
    assert not lead_starts(world, state)


def test_a_purge_starts_no_lead_and_a_restore_no_silence(make_team):
    world, state = World(make_team(), {}), State()
    world.pm |= {"turn": 900, "activity": 900}
    world.decided = 9
    lead_ran(state, world)
    world.pm |= {"turn": 450, "activity": 450}  # an older database: its numbers begin again lower
    world.decided = 3
    assert not lead_starts(world, state, 9000)
    world.pm |= {"turn": 460}
    assert lead_starts(world, state)
    lead_ran(state, world)
    world.decided = 4
    assert lead_starts(world, state)


# ---------------- the file of the state ----------------


def test_the_state_survives_a_write_and_a_bad_file(tmp_path, world):
    store, state = Store(tmp_path / "s"), State()
    begin(state, starts(world, state)[1], world.view(), 0)
    store.save(state)
    again, bad = store.load()
    assert not bad and again.tasks[1].last[DEV].end == "cut"
    assert store.file.stat().st_mode & 0o077 == 0
    store.file.write_text("{")
    assert store.load() == (State(), True)
    with pytest.raises(ValueError, match="version"):
        decode(json.dumps({"version": 99}))


def test_the_state_of_an_older_runner_is_refused_and_stays(tmp_path):
    store = Store(tmp_path / "s")
    text = json.dumps({"version": 1, "tasks": {}, "pm": {}})
    store.file.write_text(text)
    with pytest.raises(OldStateError, match="Finish or drop that work first"):
        store.load()
    assert store.file.read_text() == text


# ---------------- a whole project ----------------


@pytest.mark.parametrize("seed", range(25))
def test_a_project_is_worked_through_whatever_fails(make_team, seed):
    """No stall, no two sessions on one task, no task run without end, with sessions that fail in every way."""
    chance = random.Random(seed)
    world, state, now = World(make_team(), {40: [1, 2, 3], 41: [4, 5], 42: [6]}), State(), 0.0
    running: list[Start] = []
    for _ in range(3000):
        now += 30
        for start in starts(world, state, [Running(s.agent, s.task) for s in running], now=now):
            assert start.task not in [s.task for s in running]
            begin(state, start, world.view(), now)
            running.append(start)
        assert len([s for s in running if s.task is not None]) <= 3
        if chance.random() < 0.05:  # the runner is killed
            for start in running:
                settle(state, world.team, start, "cut", None, now)
            running.clear()
        if running:
            start = running.pop(chance.randrange(len(running)))
            end = chance.choices(["ok", "error", "cut"], [8, 1, 1])[0]
            if start.task is None and end == "ok":
                world.pm_works()
                for task_id, task in state.tasks.items():  # it gives some of the stuck tasks to another one
                    row = world.tasks.get(task_id)
                    if task.stuck and row and row["agent"] != PM and chance.random() < 0.5:
                        world.move(task_id, REVIEW if row["status_name"] == TODO else DOING, REVIEWER)
            elif start.task is not None and end == "ok" and chance.random() < 0.9:
                world.pass_on(start.task, back=chance.random() < 0.2)
            settle(state, world.team, start, end, world.view(), now, chance.choice(["same", "other"]))
        for task_id in for_people(state):
            if task_id in world.tasks:
                world.comment(task_id)  # a person answers what they are told of, and nothing else
        if not world.tasks:
            break
    assert not world.tasks, "it stalled"
