---
title: Dependencies
---

Some tasks can't be finished until another one is. You can't paint a wall that isn't built yet. In Orylunex you say so
by linking the two tasks.

## Link two tasks

Open the task that has to wait, go to its **Links** tab, press **Add blocker**, and choose the task that must be done
first.

![The Links tab: what the task is blocked by, and what it blocks](images/links-light.webp)

The tab then shows both sides:

- **Blocked by:** what must be done before this task.
- **Blocking:** what waits for this task.

A task can have up to 20 blockers. A blocker may be in another project. It still has to be done first, but the timeline
of this project doesn't draw it or count it. The runs of [recurring work](recurring-work.md) can't have blockers.

## What a link does

- The task that waits shows **Blocked**, and cannot be marked done until every blocker is done. You can still start it.
- The [timeline](timeline.md) draws an arrow, and counts the critical path along it.
- Orylunex warns you when a task starts before the task it waits for is due to end.

Two tasks can't both wait for each other, not even through other tasks. Orylunex refuses such a link.

:::note
If a task starts on the day its blocker is due, you get a date conflict, because the blocker still has until the end of
that day. Start the task the day after, or give both of them a time.
:::

## Move what follows

When you change a due date, Orylunex looks for the tasks that wait for it, and those that wait for them. It lists each
with its new date and asks:

![A dialog offers to move the two tasks that follow by two working days, with their dates before and after](images/followers-light.webp)

- **Move … tasks** moves all of them by the same number of working days. Each keeps its length.
- **Keep their dates** leaves the other tasks alone. If the dates no longer fit, the timeline shows a date conflict.

This also works when you make a due date earlier. Orylunex then offers to move the tasks after it to earlier dates too.
It doesn't ask when you change the dates of several tasks at once with **Select**.

Days off are skipped. With a working week of Monday to Friday, a task due on Friday that moves by one working day is due
on Monday.
