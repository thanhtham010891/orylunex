"""The refusals an agent reads. A thing outside the agent's projects fails exactly
as one that does not exist: both go through `not_found`."""


class ToolError(Exception):
    """A refusal the assistant reads: a sentence that says what to change."""


class FinalError(ToolError):
    """A refusal whose text is said as it is, without the prefixes of the toolbox."""


class RefusedError(ToolError):
    """The agent may no longer work (disabled, or given a new token, since its request was authenticated)."""


class PausedError(ToolError):
    """A person paused the agents of the project: the same call may work later."""


class MissingError(ToolError):
    """What the call names does not exist, or is out of the agent's reach: one and the same refusal."""


class UpgradedError(FinalError):
    """The database file was upgraded since it was opened: the connection must be opened again."""


GENERIC = "Something went wrong in Orylunex, and nothing was changed."
UPGRADED = "Orylunex was upgraded: try again."
NO_LONGER_ALLOWED = "This agent may no longer work in Orylunex: ask a person."
ROLE_REFUSED = "You are a {role} in project {code}: {tool} is not allowed there"
OTHER_MEMBER_PROJECT = "Task {id} is in project {code}: link tasks of two projects with link_tasks"
TOO_MANY_QUESTIONS = "Too many questions wait for an answer in Orylunex: wait for some to be answered"
NO_ROOM = "Orylunex has no room for this file: ask a person"
# The texts of a refused writing call are said after "Nothing was changed. ", which the toolbox adds once.
PAUSED = "A person paused the agents of {code}: read only until they are resumed."
ALREADY_ANSWERED = "Question {id} is already answered"
NOW_OWNERS = "Question {id} now waits for a person: leave it."
EITHER_ANSWER = "Give either answer or pass_to_owner: true"
REPORTS_FULL = "{code} has had {max} reports today: post again tomorrow."
PROJECT_QUESTIONS_FULL = "{max} questions of {code} wait for a person: wait for some to be answered."

SAY_WHY = "This waits for {who}: send it again with `why`, the reasons of whoever is to agree."
EMPTY_BRIEF = "A Brief says something: only people empty it."
SAME_BRIEF = "That is the Brief of now, word for word."
SAY_NOT_TRIED = (
    "Say with `not_tried` what of milestone {id} nobody ran or looked at, and how a person tries it; empty when all of"
    " it was tried."
)
ONE_PROJECT = "What has to be agreed names one project only: make a call for each."
NOT_REPORTED = "The code of task {id} is not reported yet: its session just ended. Try again in a few minutes."
CODE_ALONE = "Task {id} has code to merge: finish it in a call of its own, which changes nothing else."
CODE_NOWHERE = "The code of task {id} has nowhere to go: link it with `link_tasks` as a blocker of one open milestone."
TEAMMATE_CLOSES = "A teammate finishes no task: assign task {id} to the PM, who does."
TEAMMATE_FINISHED = "Task {id} is finished: only the PM changes it."
TEAMMATE_MILESTONE = "Task {id} is a milestone: only the PM changes it. Call the PM in a comment to say what should."
TEAMMATE_FIELDS = (
    "Call the PM (`@` and its id) in a comment on task {id} to say what should change ({fields}): it decides."
)

SAY_FIRST = "Say on task {id} what you did and what is left (`add_comment`), then assign it."
CANNOT_TAKE_WORK = "Actor {id} cannot be given work: it is disabled"
OTHER_TASK = "This session works on task {id} only."
NOT_IN_SESSION = "This session works on task {id} only: {tool} is not one of its tools."


def not_found(noun: str, value: int | str) -> ToolError:
    """`{noun} {value} not found`: the one text for a thing that does not exist and for one outside the agent's
    projects (a project's code upper-cased as given)."""
    return MissingError(f"{noun} {value} not found")
