---
title: Timeline
---

The timeline shows every task that has a due date as a bar, from its start to its end. Open it with the **Timeline** tab
of a project.

![The timeline of a project: its tasks as bars, arrows from each task to the one that waits for it, and the critical path in red](/assets/screenshots/timeline-light.png)

## Read the chart

| You see            | It means                                                                                      |
| ------------------ | --------------------------------------------------------------------------------------------- |
| A bar              | A task, from its start date to its due date. Without a start date, it covers its due day only |
| A red bar          | A task on the critical path                                                                   |
| A diamond          | A milestone                                                                                   |
| An arrow           | The task at its end waits for the task at its start. Click an arrow to follow it              |
| A bar with stripes | A task on hold                                                                                |
| A pale green bar   | A finished task                                                                               |
| A shaded column    | A day off. Not shown in **Months**                                                            |
| The vertical line  | Today                                                                                         |

Change the scale with **Days**, **Weeks** and **Months**. Tasks without a due date have no bar. They are listed under
**Without due date**. Give a task a due date to see it on the chart.

## The critical path

The critical path is the longest chain of unfinished tasks in which each one waits for the one before it. Its length
tells you **how many working days of work are left**, even if everything goes well.

Say the design takes 4 days, and the building that follows takes 5. The path is then 9 days long. If someone writes the
texts in 3 days while the design is going on, the texts are not on the path.

Its tasks are marked **Critical**. If one of them takes a day longer, the project ends a day later. When you are short
of time, look at these tasks first.

What it counts:

- Only unfinished tasks with a due date. A finished task leaves the path.
- The full length of each task, also when someone has already begun it.
- Working days only, as set in **Settings**. A task from Friday to Monday counts 2 days when the weekend is off.
- Tasks on hold too, because waiting takes time.
- Milestones as 0 days.

If two chains are equally long, only one of them is marked. The tasks of the other have no slack, so they can't be late
either.

If none of your tasks are linked, there is no chain. The longest task is then marked **Longest** and has a red outline.

## Slack

The other tasks have some **slack**, which is the number of working days they can be late before the project ends later.
You can leave a task with 10 days of slack for now, but keep an eye on one that has only 1.

## Date conflicts

A date conflict is a task that starts before the task it waits for is due to end. The timeline lists them so that you
can fix the dates. You can also leave a conflict as it is. It is only a warning.

## Keep the plan you agreed on

When everyone agrees on the plan, press **Save baseline**. Orylunex remembers the dates as they are now, and you can
compare them with the plan later. The timeline then shows:

- a thin gray line under each bar, where the task was planned to be
- how late a task is against that plan, such as **+2d**
- at the top, when the plan was going to end and when it ends now

**Update baseline** replaces it with the dates of today. Each project has one baseline, and only the timeline of a
project shows it.

## Working days and holidays

An admin sets the days you work, and your holidays, in **Settings** → **General**. Orylunex uses them to count the
critical path and the slack, and to move tasks. The dates you typed stay as they are.
