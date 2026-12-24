"""What starts, by tables; then a whole project worked through with random faults."""

import json
import random
from dataclasses import asdict

import pytest
from runner_world import DEV, LEAD, PM, TESTER, World

from orylunex.runner.choose import Running, Start, begin, candidates, choose, observe, settle, stick
from orylunex.runner.quota import Allowance
from orylunex.runner.state import Last, State, Store, TaskState, decode

FREE = Allowance()


@pytest.fixture
def world(make_team):
    return World(make_team(), {40: [1, 2], 41: [3]})


def starts(world, state, running=(), may=FREE, now=0.0):
    observe(state, world.team, world.answers())
    return choose(state, world.team, world.answers(), list(running), may, now)


def names(found):
    return [(s.step, s.task) for s in found]


def test_the_pm_and_new_work_of_the_first_milestone_only(world):
    assert names(starts(world, State())) == [("plan", None), ("develop", 1), ("develop", 2)]


def test_finishing_comes_before_starting(world):
    world.move(1, "Ready to merge", LEAD)
    world.add(4, 40, "Testing", TESTER)
    world.add(5, 40, "Review", LEAD)
    world.add(6, 40, "In progress", DEV)
    state = State(tasks={6: TaskState(log=[{}])})
    found = candidates(state, world.team, world.answers(), 0)
    assert names(s for _, s in found) == [("merge", 1), ("develop", 6), ("test", 4), ("review", 5), ("develop", 2)]


def test_the_next_milestone_starts_when_the_first_is_finished(world):
    state = State()
    world.finish(1)
    assert ("develop", 3) not in names(starts(world, state))
    world.finish(2)
    assert ("develop", 3) in names(starts(world, state))


def test_the_third_milestone_waits_until_the_first_is_approved(make_team):
    world, state = World(make_team(), {40: [1], 41: [2], 42: [3]}), State(order=[40, 41])
    world.finish(1), world.finish(2)
    assert 3 not in [s.task for s in starts(world, state)]
    world.milestones.remove(40)
    assert next(s for s in starts(world, state) if s.task == 3).milestone == 42


def test_a_moved_due_date_changes_no_milestone_that_has_a_branch(world):
    state = State(order=[40, 41])
    world.add(9, 42, "To do", DEV)
    world.milestones = [42, 41, 40]
    assert names(s for s in starts(world, state) if s.task) == [("develop", 1), ("develop", 2), ("develop", 3)]


def test_a_milestone_sent_back_goes_first_and_stops_no_other(world):
    state = State(order=[40, 41], handed=[40])
    world.finish(1), world.finish(2)
    world.add(8, 40, "To do", DEV)
    assert names(s for s in starts(world, state) if s.task) == [("develop", 8), ("develop", 3)]


def test_a_task_without_a_milestone_goes_to_the_one_not_handed_over(world):
    world.add(9, None, "To do", DEV)
    state = State()
    assert next(s for s in starts(world, state) if s.task == 9).milestone == 40
    world.finish(1), world.finish(2)
    assert next(s for s in starts(world, state) if s.task == 9).milestone == 41


def test_one_merge_at_a_time(world):
    for task in (1, 2):
        world.move(task, "Ready to merge", LEAD)
    assert names(starts(world, State())) == [("plan", None), ("merge", 1)]
    assert names(starts(world, State(), [Running(LEAD, "merge", 1)])) == [("plan", None)]


def test_a_paused_project_starts_nothing_and_nothing_comes_back(world):
    state = State()
    run(world, state, 1, "ok", hand_over=False)
    state.tasks[1].last[DEV].end = "done"
    world.paused = True
    world.hidden.add(1)
    assert starts(world, state) == []
    world.paused = False
    world.hidden.clear()
    assert ("develop", 1) not in names(starts(world, state))


def run(world, state, task, end, *, hand_over=True, now=0.0):
    start = next(s for s in starts(world, state, now=now) if s.task == task)
    begin(state, start, world.answers(), now)
    if hand_over:
        world.pass_on(task)
    return settle(state, world.team, start, end, world.answers()[start.agent], now)


def test_a_run_without_a_hand_over_is_tried_once_more_then_stuck(world):
    state = State()
    assert run(world, state, 1, "ok", hand_over=False) == "stopped before handing over, once more"
    assert next(s for s in starts(world, state) if s.task == 1).again
    assert run(world, state, 1, "ok", hand_over=False).startswith("stuck")
    assert 1 not in [s.task for s in starts(world, state)]
    world.comment(1)
    assert 1 in [s.task for s in starts(world, state)]


def test_errors_wait_then_stick(world):
    state = State()
    run(world, state, 1, "error", hand_over=False)
    assert 1 not in [s.task for s in starts(world, state, now=59)]
    run(world, state, 1, "error", hand_over=False, now=60)
    assert 1 not in [s.task for s in starts(world, state, now=300)]
    assert run(world, state, 1, "error", hand_over=False, now=361).startswith("stuck")


def test_a_cut_counts_against_nothing(world):
    state = State()
    for _ in range(30):
        assert run(world, state, 1, "cut", hand_over=False) == "goes on later"
    assert state.tasks[1].runs == 0


def test_a_session_told_to_stop_that_does_counts_against_nothing(world):
    state = State()
    for _ in range(5):
        assert run(world, state, 1, "asked", hand_over=False) == "goes on later"
    assert (state.tasks[1].runs, state.tasks[1].last[DEV].tries) == (0, 0)
    assert run(world, state, 1, "asked") == "handed over"


def test_a_run_whose_runner_was_killed_counts_against_nothing(world):
    state = State()
    run(world, state, 1, "ok")
    begin(state, next(s for s in starts(world, state) if s.task == 1), world.answers(), 0)
    assert state.tasks[1].runs == 2
    text = json.dumps({"version": 1, **asdict(state)})
    assert decode(text).tasks[1].runs == 1 and decode(text, at_work=True).tasks[1].runs == 2


def test_twenty_runs_are_the_most(world):
    state = State()
    state.task(1).runs = 19
    assert run(world, state, 1, "ok", hand_over=False).startswith("stuck: 20 runs")


def test_a_task_stuck_after_it_took_a_note_stays_stuck(world):
    state = State()
    run(world, state, 1, "ok", hand_over=False)
    start = next(s for s in starts(world, state) if s.task == 1)
    begin(state, start, world.answers(), 0)
    world.comment(1)
    state.tasks[1].last[DEV].turn = world.tasks[1]["turn"]  # the session was given it
    assert settle(state, world.team, start, "ok", world.answers()[DEV], 0).startswith("stuck")
    assert 1 not in [s.task for s in starts(world, state)] and state.tasks[1].stuck


def test_a_purge_starts_no_pm(world):
    state = State()
    begin(state, starts(world, state)[0], world.answers(), 0)
    settle(state, world.team, Start(PM, "plan"), "ok", world.answers()[PM], 0)
    world.pm |= {"turn": 0, "activity": 0}  # the newest events went with their task
    assert None not in [s.task for s in starts(world, state, now=9000)]


def test_work_sent_back_starts_again(world):
    state = State()
    assert run(world, state, 1, "ok") == "handed over"
    assert names(s for s in starts(world, state) if s.task == 1) == [("review", 1)]
    begin(state, Start(LEAD, "review", 1, world.tasks[1]["turn"], 40), world.answers(), 0)
    world.move(1, "In progress", DEV)
    assert names(s for s in starts(world, state) if s.task == 1) == [("develop", 1)]


def test_the_limits_of_sessions_and_of_begun_tasks(make_team):
    team = make_team(limits="sessions = 2\nunfinished_tasks = 1")
    world = World(team, {40: [1, 2, 3]})
    assert names(starts(world, State())) == [("plan", None), ("develop", 1)]
    state = State(tasks={7: TaskState(log=[{}])})
    world.add(7, 40, "Review", LEAD)
    assert names(starts(world, state)) == [("plan", None), ("review", 7)]
    world.tasks[7]["waits"] = "question"
    world.hidden.add(7)
    assert names(starts(world, state)) == [("plan", None), ("develop", 1)]


def test_one_session_in_all_is_the_pm_first(world):
    may = Allowance(single=True)
    assert names(starts(world, State(), may=may)) == [("plan", None)]
    assert starts(world, State(), [Running(PM, "plan", None)], may) == []


def test_the_pm_starts_for_something_new_only(world):
    state = State()

    def go(now, end="ok"):
        found = [s for s in starts(world, state, now=now) if s.task is None]
        if found:
            begin(state, found[0], world.answers(), now)
            settle(state, world.team, found[0], end, world.answers()[PM], now)
        return bool(found)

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


@pytest.mark.parametrize("answers", [True, False])
def test_a_merge_that_waits_for_its_packages_keeps_its_work(world, answers):
    state = State()
    world.add(7, 40, "Ready to merge", LEAD)
    start = next(s for s in starts(world, state) if s.step == "merge")
    begin(state, start, world.answers(), 0)
    world.statuses[4] = "Merge"  # renamed meanwhile
    settle(state, world.team, start, "install", world.answers()[LEAD] if answers else None, 0)
    assert state.tasks[7].last[LEAD].install


def test_a_milestone_that_is_not_shown_yet_waits(make_team):
    """Orylunex shows the first ten: the work of the next is no work without a milestone."""
    world, state = World(make_team(), {m: [100 + m] for m in range(1, 12)}), State()
    answers = world.answers()
    for answer in answers.values():
        answer["milestones"] = answer["milestones"][:10]
    found = choose(state, world.team, answers, [], FREE, 0)
    assert 111 not in [s.task for s in found] and state.order == []


def test_stuck_tasks_and_those_of_people_hold_no_new_one(make_team):
    world, state = World(make_team(), {40: list(range(1, 9))}), State(order=[40])
    for task in range(1, 6):
        state.tasks[task] = TaskState(milestone=40, runs=2, last={DEV: Last(100 + task, "develop", "done")})
        stick(state, task, world.answers()[DEV], 100 + task, "you refused")
    assert ("develop", 6) in names(starts(world, state))


def test_after_a_restore_the_pm_hears_of_new_events(make_team):
    world, state = World(make_team(), {}), State()
    world.pm |= {"turn": 900, "activity": 900}
    begin(state, Start(PM, "plan"), world.answers(), 0)
    settle(state, world.team, Start(PM, "plan"), "ok", world.answers()[PM], 0)
    assert names(starts(world, state)) == []
    world.pm |= {"turn": 450, "activity": 450}  # an older database: its numbers begin again lower
    starts(world, state)
    world.pm |= {"turn": 460, "activity": 460}
    assert names(starts(world, state, now=1e6)) == [("plan", None)]


def test_the_state_survives_a_write_and_a_bad_file(tmp_path, world):
    store, state = Store(tmp_path / "s"), State()
    begin(state, starts(world, state)[1], world.answers(), 0)
    store.save(state)
    again, bad = store.load()
    assert not bad and again.tasks[1].last[DEV].end == "cut"
    assert store.file.stat().st_mode & 0o077 == 0
    store.file.write_text("{")
    assert store.load() == (State(), True)
    with pytest.raises(ValueError, match="version"):
        decode(json.dumps({"version": 99}))


@pytest.mark.parametrize("seed", range(25))
def test_a_project_is_worked_through_whatever_fails(make_team, seed):
    """No stall, no two sessions on one task, no task run without end, with sessions that fail in every way."""
    chance = random.Random(seed)
    world, state, now = World(make_team(), {40: [1, 2, 3], 41: [4, 5], 42: [6]}), State(), 0.0
    running: list[Start] = []
    for _ in range(3000):
        now += 30
        for start in starts(world, state, [Running(s.agent, s.step, s.task) for s in running], now=now):
            assert start.task is None or start.task not in [s.task for s in running]
            begin(state, start, world.answers(), now)
            running.append(start)
        assert len([s for s in running if s.task is not None]) <= 3
        assert len([s for s in running if s.step == "merge"]) <= 1
        if chance.random() < 0.05:  # the runner is killed
            for start in running:
                settle(state, world.team, start, "cut", None, now)
            running.clear()
        if running:
            start = running.pop(chance.randrange(len(running)))
            end = chance.choices(["ok", "error", "cut"], [8, 1, 1])[0]
            if start.task is None:
                world.pm_works()
            elif end == "ok" and chance.random() < 0.9:
                world.pass_on(start.task, back=chance.random() < 0.2)
            settle(state, world.team, start, end, world.answers()[start.agent], now)
        for task_id, task in state.tasks.items():
            if task.stuck and task_id in world.tasks:
                world.comment(task_id)  # the owner answers
        if not world.tasks:
            break
    assert not world.tasks, "it stalled"
