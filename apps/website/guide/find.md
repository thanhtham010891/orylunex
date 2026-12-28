---
title: Views and search
---

This page shows the four ways to look at your tasks, and how to find one quickly.

## Four views of the same tasks

| View         | Use it to                                                                               |
| ------------ | --------------------------------------------------------------------------------------- |
| **List**     | Search, sort and change many tasks at once                                              |
| **Board**    | See what is at which step. Drag a card to change its status, or its place in the column |
| **Timeline** | See when things happen and [what delays the project](timeline.md)                       |
| **Calendar** | See what is due on which day. Drag a task to another day to change its due date         |

Each project has them, and so has Home. To see the tasks of every project together, press **⌘ K** or **Ctrl K** and
choose **All tasks**.

![The board of a project, one column for each status](/assets/screenshots/board-light.png)

When you change the order of the cards on a project's board, everyone sees the new order.

## Search

The search box above a list takes words and filters together. Press Enter to apply them.

| Type           | To see                                                                                  |
| -------------- | --------------------------------------------------------------------------------------- |
| `invoice`      | Tasks with this word in the title or the description                                    |
| `#bug`         | Tasks with this tag                                                                     |
| `!high`        | Tasks of high priority. `!medium` and `!low` work too                                   |
| `@alice`       | Tasks of this person or agent. Use `@me` for your own, and `@none` for tasks nobody has |
| `is:overdue`   | Tasks past their due date                                                               |
| `is:milestone` | Only milestones. There is also `is:task`, and `is:run` for recurring work               |
| `#12`          | Opens task 12                                                                           |

You can combine them. This finds your own important tasks that are late:

```text
@me !high is:overdue
```

The search is part of the page's address, so you can bookmark it or send it to a colleague.

## Go anywhere

Press **⌘ K** on a Mac, or **Ctrl K**, and type part of the name of a task, a project or a page.

## Keyboard shortcuts

| Key               | Does                                              |
| ----------------- | ------------------------------------------------- |
| `⌘ K` or `Ctrl K` | Find a task, a project or a page                  |
| `/`               | Go to the search box                              |
| `n`               | Add a task                                        |
| `j` `k`           | Next and previous task                            |
| `h` `l`           | Column to the left and to the right, on the board |
| `x`               | Mark the task done, or open it again              |
| `e`               | Edit the task                                     |
| `Delete`          | Move the task to the trash, after asking you      |
| `[`               | Fold the sidebar                                  |
| `?`               | Show this list                                    |

The single keys are off while you type in a field.
