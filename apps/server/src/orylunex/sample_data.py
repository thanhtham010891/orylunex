"""The content of the sample data (`orylunex sample`): its projects, tasks and schedules. `sample.py` writes them.

Days count from today. Descriptions are written in markdown, as people write them.
Links point to example.com, which is reserved for examples."""

from dataclasses import dataclass, field
from datetime import time
from typing import Any

from orylunex.tasks.models import Priority

LOW, MEDIUM, HIGH = Priority.LOW, Priority.MEDIUM, Priority.HIGH


@dataclass(frozen=True)
class Plan:
    """A sample task. `done` is the day it was finished and `status` another status it is in, by name in its project
    or by category in Home; `after` lists the titles it waits for."""

    title: str
    start: int | None = None
    due: int | None = None
    priority: Priority = MEDIUM
    done: int | None = None
    status: str | None = None
    after: tuple[str, ...] = ()
    tags: tuple[str, ...] = ()
    description: str = ""
    due_time: time | None = None
    resume: int | None = None
    milestone: bool = False


@dataclass(frozen=True)
class SampleProject:
    name: str
    color: str
    description: str
    tasks: tuple[Plan, ...]
    # Statuses added to the four defaults: (name, color, category).
    statuses: tuple[tuple[str, str, str], ...] = field(default=())


@dataclass(frozen=True)
class SampleSchedule:
    """A sample schedule. `rule` is completed with the start date and, for a fixed one, the org's time zone."""

    title: str
    rule: dict[str, Any]
    description: str
    priority: Priority = MEDIUM
    project: str | None = None


# How agents name each sample project, by its name.
PROJECT_CODES = {
    "Website relaunch": "WEB",
    "Mobile app": "APP",
    "Office move": "OFFICE",
    "Hiring a product designer": "HIRE",
}

PROJECTS = (
    SampleProject(
        "Website relaunch",
        "indigo",
        "New design, faster pages and a simpler checkout.",
        (
            Plan(
                "Interview five customers",
                -20,
                -15,
                HIGH,
                done=-15,
                tags=("research",),
                description="Ask how they **find**, **compare** and **buy**. Notes go in the "
                "[research folder](https://example.com/research).",
            ),
            Plan(
                "Agree on the sitemap",
                -15,
                -12,
                done=-12,
                after=("Interview five customers",),
                description="Top level:\n\n1. Shop\n2. Guides\n3. Support\n4. About us",
            ),
            Plan(
                "Design the home page",
                -12,
                -5,
                HIGH,
                done=-4,
                after=("Agree on the sitemap",),
                tags=("design",),
                description="> The first screen says what we sell and where to start.\n\n"
                "Mock-ups: https://example.com/design/home\n\n- [x] Desktop layout\n- [x] Phone layout\n"
                "- [x] Dark theme",
            ),
            # A decision is a task too: its text is the document, and finished means agreed.
            Plan(
                "Decision: guests pay without an account",
                -14,
                -10,
                HIGH,
                done=-10,
                after=("Interview five customers",),
                tags=("dec",),
                description="**Decided:** guests can pay without an account.\n\n"
                "**Why:** three of five customers left when the shop asked them to sign up.\n\n"
                "**Rejected:** an account made silently, as people would get emails they did not ask for.",
            ),
            Plan(
                "Design the checkout",
                -8,
                -1,
                HIGH,
                status="Review",
                after=("Agree on the sitemap", "Decision: guests pay without an account"),
                tags=("design",),
                description="**Two steps at most.** Guests can pay without an account.\n\n"
                "| Step | Asks for |\n|---|---|\n| 1 | address and delivery |\n| 2 | payment |\n\n"
                "- [x] Cart\n- [x] Payment\n- [x] Confirmation\n- [ ] Error states",
            ),
            Plan(
                "Build the home page",
                -4,
                4,
                HIGH,
                status="In progress",
                after=("Design the home page",),
                tags=("web",),
                description="Follow the mock-ups. Done when:\n\n- [x] it loads in under **2 s** on a phone\n"
                "- [ ] it passes the accessibility check",
            ),
            Plan(
                "Build the checkout",
                1,
                11,
                HIGH,
                after=("Design the checkout",),
                tags=("web", "payments"),
                description="Use the payment provider's test keys until launch. Run `npm run e2e` before each merge.",
            ),
            Plan(
                "Write the product pages",
                -3,
                6,
                status="In progress",
                tags=("content",),
                description="One page per product: *what it is*, *who it is for*, *what it costs*.",
            ),
            Plan("Choose new photos", -6, -2, LOW, tags=("content",), description="~~Stock photos~~ our own team."),
            Plan(
                "Translate into French",
                7,
                14,
                LOW,
                status="On hold",
                resume=7,
                after=("Write the product pages",),
                description="On hold until the product pages are final: *translating twice costs twice*.",
            ),
            Plan(
                "Test on phones and tablets",
                12,
                16,
                after=("Build the home page", "Build the checkout"),
                description="- iPhone and Android, the two latest versions\n- a tablet in both orientations\n"
                "- a slow connection",
            ),
            Plan(
                "Redirect the old addresses",
                13,
                15,
                after=("Agree on the sitemap",),
                tags=("web",),
                description="Every old address answers `301` to its new page. The list is in the "
                "[sitemap sheet](https://example.com/sitemap).",
            ),
            Plan(
                "Website goes live",
                due=18,
                priority=HIGH,
                after=("Test on phones and tablets",),
                milestone=True,
                description="**Go** when the checkout has passed the tests and the redirects are in place.",
            ),
            Plan("Collect feedback after the launch", 19, 26, LOW, after=("Website goes live",)),
        ),
        statuses=(("Review", "violet", "in_progress"),),
    ),
    SampleProject(
        "Mobile app",
        "teal",
        "First public version for iOS and Android.",
        (
            Plan("Choose the push notification service", -18, -13, done=-14, tags=("research",)),
            Plan(
                "Sign in with a passkey",
                -13,
                -4,
                HIGH,
                done=-3,
                tags=("app",),
                description="Passkey first, a code by email as the fallback. See the "
                "[guide](https://example.com/passkeys).",
            ),
            Plan(
                "Offline mode",
                -5,
                8,
                HIGH,
                status="In progress",
                after=("Sign in with a passkey",),
                tags=("app",),
                description="Keep the last **7 days** on the phone. Changes made offline are sent when the "
                "connection comes back.",
            ),
            Plan(
                "Fix the crash when rotating the screen",
                -2,
                0,
                HIGH,
                status="In progress",
                tags=("bug",),
                description="Steps:\n\n1. Open a task\n2. Rotate the phone\n\n```\n"
                "IllegalStateException: view not attached\n```",
            ),
            Plan("Push notifications", 5, 13, after=("Choose the push notification service",), tags=("app",)),
            Plan("Store screenshots and texts", 9, 13, LOW, tags=("content",)),
            Plan(
                "Beta with twenty testers",
                14,
                24,
                after=("Offline mode", "Push notifications"),
                description="Half on iOS, half on Android. Ask them **one** question a week.",
            ),
            Plan("Submit to the stores", due=27, after=("Beta with twenty testers",), milestone=True),
        ),
    ),
    SampleProject(
        "Office move",
        "amber",
        "Keys on the first day, everyone at their desk on the second.",
        (
            Plan("Sign the lease", due=-10, priority=HIGH, done=-11),
            Plan(
                "Compare moving companies",
                -9,
                -3,
                status="In progress",
                description="| Company | Quote | Insured |\n|---|---|---|\n| North Movers | 1,800 | yes |\n"
                "| Quick Van | 1,450 | *asking* |\n\n- [x] Three quotes\n- [ ] Insurance",
            ),
            Plan(
                "Order the internet line",
                -4,
                2,
                HIGH,
                status="On hold",
                description="Waiting for the **building's answer** about the fibre box.",
            ),
            Plan(
                "Draw the seating plan", 2, 6, LOW, description="- quiet desks near the windows\n- each team together"
            ),
            Plan("Pack the archive", 8, 12, after=("Draw the seating plan",)),
            Plan(
                "Moving day",
                due=20,
                priority=HIGH,
                after=("Compare moving companies", "Pack the archive"),
                milestone=True,
            ),
        ),
    ),
    SampleProject(
        "Hiring a product designer",
        "violet",
        "A designer for the app and the website, starting next quarter.",
        (
            Plan(
                "Write the job description",
                -16,
                -12,
                done=-12,
                tags=("hiring",),
                description="**Must have:** a portfolio of shipped products.\n\n**Nice to have:**\n\n"
                "- design systems\n- user research",
            ),
            Plan(
                "Publish the job ad",
                -11,
                -10,
                done=-10,
                after=("Write the job description",),
                tags=("hiring",),
                description="On our [careers page](https://example.com/careers) and two job boards.",
            ),
            Plan(
                "Screen the applications",
                -9,
                1,
                status="In progress",
                after=("Publish the job ad",),
                tags=("hiring",),
                description="Answer every applicant within **5 working days**, a yes or a no.\n\n"
                "- [x] Portfolio\n- [ ] Experience\n- [ ] Availability",
            ),
            Plan(
                "First interviews",
                2,
                8,
                after=("Screen the applications",),
                description="45 minutes:\n\n1. Their best project (20 min)\n2. Our product (15 min)\n"
                "3. Their questions (10 min)",
            ),
            Plan(
                "Design exercise",
                9,
                14,
                status="On hold",
                after=("First interviews",),
                description="> Redesign the task page for a phone.\n\nPaid, and limited to *four hours*.",
            ),
            Plan("Final interviews", 15, 18, HIGH, after=("Design exercise",)),
            Plan(
                "Offer signed",
                due=22,
                priority=HIGH,
                after=("Final interviews",),
                milestone=True,
                description="The contract template is in the [HR folder](https://example.com/hr).",
            ),
        ),
        statuses=(("Waiting for candidate", "amber", "pending"),),
    ),
)

INBOX = (
    Plan(
        "Call the accountant",
        due=0,
        priority=HIGH,
        due_time=time(15, 0),
        description="About the **quarterly VAT**: have the invoices of the quarter ready.",
    ),
    Plan("Renew the domain name", due=1, tags=("admin",), description="Renew for **2 years**. Login in the vault."),
    Plan("Book the meeting room for Friday", due=-1, priority=LOW),
    Plan(
        "Read the security report",
        priority=LOW,
        description="Start with the *summary* and the findings marked `high`.",
    ),
    Plan(
        "Idea: a monthly newsletter",
        priority=LOW,
        tags=("ideas",),
        description="- one customer story\n- what we shipped\n- one tip",
    ),
    Plan("Thank the interviewed customers", due=-13, done=-13),
    Plan(
        "Update the team page",
        due=3,
        priority=LOW,
        tags=("content",),
        description="Add the two new people. Photos: https://example.com/team",
    ),
    Plan("Order business cards", due=5, priority=LOW),
    Plan(
        "Check the backup",
        due=-2,
        tags=("admin",),
        description="Restore last night's copy on a spare machine:\n\n```\norylunex backup restore-test.db\n```",
    ),
)

SCHEDULES = (
    SampleSchedule(
        "Daily stand-up",
        {"trigger": "fixed", "frequency": "weekly", "weekdays": [0, 1, 2, 3, 4], "time": "09:00"},
        "Three questions:\n\n1. What did I do?\n2. What is next?\n3. **What is in the way?**",
        project="Website relaunch",
    ),
    SampleSchedule(
        "Weekly report",
        {"trigger": "fixed", "frequency": "weekly", "weekdays": [4], "missed": "stack"},
        "Send to the team before **17:00**. Template: [weekly report](https://example.com/report).\n\n"
        "- [ ] Numbers\n- [ ] Risks\n- [ ] Next week",
        priority=HIGH,
    ),
    SampleSchedule(
        "Water the plants",
        {"trigger": "after_completion", "frequency": "daily", "interval": 3},
        "*Not* the cactus: once a month is enough.",
        priority=LOW,
        project="Office move",
    ),
    SampleSchedule(
        "Send the invoices",
        {"trigger": "fixed", "frequency": "monthly"},
        "- [ ] hours of the month\n- [ ] expenses with receipts\n- [ ] send from the `billing` address",
        priority=HIGH,
    ),
)
