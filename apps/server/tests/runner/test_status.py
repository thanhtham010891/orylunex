"""Why nothing runs, in one line."""

from runner_world import PM, TODO, World

from orylunex.runner.choose import stick
from orylunex.runner.state import State, TaskState
from orylunex.runner.status import idle_line


def line(world, state=None):
    return idle_line(state or State(), world.view(), 0, "")


def test_what_waits_for_a_person_is_counted(make_team):
    world = World(make_team(), {})
    world.add(5, None, TODO, PM)
    world.tasks[5]["waits"] = "question"
    assert line(world) == "nothing runs; 1 open tasks (1 for an answer)"


def test_a_milestone_that_waits_for_approval_and_the_work_behind_it(make_team):
    world = World(make_team(), {40: [], 41: [], 42: [1, 2, 3]})
    said = line(world, State(order=[40, 41]))
    assert "3 for an earlier milestone" in said
    assert "the lead to propose the end of milestone 40, 41" in said
    world.closing = {40: [1, None]}  # its end is proposed: it waits for a person, and no longer for the lead
    world.waits_person = 1
    said = line(world, State(order=[40, 41]))
    assert "the end of milestone 41" in said and "1 proposal for you, in Waiting for you" in said


def test_a_proposal_is_told_before_there_is_any_task(make_team):
    world = World(make_team(), {})
    world.waits_person = 2
    assert line(world) == "nothing runs; 0 open tasks (2 proposals for you, in Waiting for you)"


def test_what_is_stuck_or_to_be_merged_is_counted(make_team):
    world, state = World(make_team(), {40: [1, 2]}), State(order=[40])
    state.tasks[1] = TaskState(milestone=40)
    stick(state, world.view(), 1, 1, "you refused", "")
    world.move(2, "Acceptance", PM)
    world.codes[2] = "c" * 40
    world.close(2)
    assert "1 stuck" in line(world, state) and "1 to be merged" in line(world, state)
