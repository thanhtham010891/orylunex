"""Why nothing runs, in one line."""

from runner_world import DEV, LEAD, PM, World

from orylunex.runner.choose import stick
from orylunex.runner.state import Last, State, TaskState
from orylunex.runner.status import idle_line


def line(world, state=None):
    view = world.answers()[PM]
    return idle_line(state or State(), view, 0, "", view)


def test_a_task_of_the_pm_needs_no_milestone(make_team):
    world = World(make_team(), {})
    world.add(5, None, "To do", PM)
    world.tasks[5]["waits"] = "question"
    assert line(world) == "nothing runs; 1 open tasks (1 for an answer)"
    world.add(6, None, "To do", DEV)
    assert "1 tasks have no milestone to go into" in line(world)


def test_a_milestone_that_waits_for_approval_and_the_work_behind_it(make_team):
    world = World(make_team(), {40: [], 41: [], 42: [1, 2, 3]})
    said = line(world, State(order=[40, 41], handed=[40, 41]))
    assert "3 for an earlier milestone" in said
    assert "your answer in Orylunex on milestone 40, 41, once its PM asked" in said


def test_what_is_stuck_is_counted(make_team):
    world, state = World(make_team(), {40: [1]}), State(order=[40])
    state.tasks[1] = TaskState(milestone=40, last={LEAD: Last(1, "review", "done")})
    stick(state, 1, world.answers()[DEV], 1, "you refused")
    assert "1 stuck" in line(world, state)
