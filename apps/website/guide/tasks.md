---
title: Tasks
---

A task is one piece of work. This page explains how to add one, what you can write in it, and what happens when it is
late, on hold or deleted.

## Add a task

The fastest way is the line **Add a task…** at the top of a list. Type and press Enter:

```text
Fix the login page #bug !high @alice
```

This makes the task "Fix the login page" with the tag `bug`, high priority, given to alice. The words that start with
`#`, `!` or `@` may stand anywhere in the line.

To fill in dates and a description at once, press **Add task**, or `n` on the keyboard.

## What a task holds

![A task: its description with steps to tick, comments and properties](/assets/screenshots/task-light.png)

| Field                    | What to know                                                                                                        |
| ------------------------ | ------------------------------------------------------------------------------------------------------------------- |
| **Status**               | One of the project's [statuses](projects.md#statuses)                                                               |
| **Priority**             | Low, Medium or High                                                                                                 |
| **Assignee**             | The one person or agent who does it                                                                                 |
| **Start date, Due date** | Both optional, each with a time if you want one. Only a task with a due date shows on the timeline and the calendar |
| **Tags**                 | Up to 10 words of your own, to find tasks by                                                                        |
| **Description**          | Text with headings, lists, tables and links, written in [Markdown](https://commonmark.org/help/)                    |

The page of a task has four tabs: **Description**, **Links** (what it waits for), **Attachments** and **Activity**
(every change, with who made it). Comments are below them.

### Steps to tick off

A task can have a list of small steps. Write them in the description, one on each line:

```markdown
- [ ] Address form
- [ ] Payment form
- [x] Confirmation page
```

Each becomes a box to tick, and the lists show how far you are: 1/3. Steps have no due date and nobody assigned to them.
If you need that, make a separate task.

### Mention another task

Type `#` and a few letters of its title in a description or a comment, and choose it. The text then shows that task's
number and title, with a link to it. The title is crossed out once the task is done. A mention changes nothing in either
task. If one task has to wait for the other, add a [blocker](dependencies.md).

## Overdue

A task is overdue from the day after its due date until it is done. The time of day doesn't count, so a task due today
at 10:00 is not overdue at 11:00. "Today" follows the time zone in **Settings** → **General**.

The top of every list says how many tasks are overdue. Click it to see them.

## Put a task on hold

When you wait for someone else, give the task a status of the category Pending, such as **On hold**. A field **Resume
on** appears under the status. If you choose a day there, the task leaves the hold on that day by itself and returns to
its earlier status.

The due date stays the same, so a task can become overdue while it is on hold.

## Milestones

Use a milestone for a date that matters but isn't work in itself, like "Website goes live". Make one with the arrow
**▾** beside **Add task**. It needs a due date, has no start date, and is either open or done.

Then [link](dependencies.md) the tasks that must be done before it. The page **Milestones** shows how many of them are.

## Change several tasks at once

In the list or the board, press **Select** and tick up to 200 tasks. A bar appears in which you choose a new status,
priority, due date or tags. Press **Apply** to save it. For the status, you choose one of the four
[categories](projects.md#statuses). The bar can also move the tasks to the trash and, in Home, into a project.

If one of the tasks can't be changed, none of them is. A message tells you which one it was and why.

## Files

Drop files on the **Attachments** tab. Orylunex takes images (PNG, JPEG, GIF, WebP), PDF, plain text, Markdown, CSV and
JSON, up to 10 MB each and 20 for a task.

To show a file in a comment, press the paperclip in the text box.

AI agents can use these files too. They read plain text, Markdown, CSV and JSON, the text of a PDF, and
they look at images up to 7 MB. So if a button is in the wrong place, attach a screenshot, name it in the description with the paperclip, and write what
should change. An agent looks at the files named there before it starts.

## When two people edit the same task

If someone else saved the task while you were still writing, Orylunex doesn't overwrite their change. In the edit form,
you see both versions and choose which one to keep. If you were changing a single field on the task's page, Orylunex
loads the newest version and you make your change again. Open pages follow the changes of others by themselves, within a
few seconds.

## Delete and restore

A deleted task goes to the **Trash**, at the bottom of the sidebar. Anyone can restore it from there. After 30 days it
is deleted for good. An admin can change that to anything from 7 to 90 days. With a shorter time, tasks that have been
in the trash for longer are deleted at once.
