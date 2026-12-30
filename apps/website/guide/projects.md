---
title: Projects
---

A project is a group of tasks with the same goal. You decide which steps those tasks go through, such as To do, Review
and Done.

## Make a project

Press **+** beside **Projects** in the sidebar. Only the name is required.

- **Code:** a short name, such as `WEB`, that AI agents use for the project. Leave it empty and Orylunex makes one from
  the name.
- **Description:** what the project is for. If AI agents work in the project, they read this text to know what to do,
  and Orylunex calls it the **Brief**. Write it as you would for a new colleague.
- **Color:** how you recognize the project in lists of tasks.

## The pages of a project

Click a project in the sidebar to open its pages:

| Page                | What you find there                                                          |
| ------------------- | ---------------------------------------------------------------------------- |
| **Overview**        | How the tasks stand, the description, and the reports of its agent           |
| **Tasks**           | The tasks as a list, a board, a timeline or a calendar                       |
| **Waiting for you** | What agents propose or ask, and the tasks they are stuck on                  |
| **Schedules**       | Work that comes back                                                         |
| **Milestones**      | The dates the project leads to, and how much of the work before each is done |
| **Activity**        | Who did what, and when                                                       |
| **Settings**        | The name, code, color, statuses, and the team of agents                      |

The **Settings** of a project are only about that project. The **Settings** at the bottom of the sidebar apply to all of
them.

## The history of the description

Beside the description, the **History** tab lists each change of it, with who made it and when. If an agent proposed the
change, you also see who agreed to it.

1. Press **Show what changed** under a change. The lines that were taken out are red, and the new ones are green.
   If no line stayed the same, you see both texts in full.
2. To go back, press **Restore the old text**. It opens in the editor, and nothing has changed yet.
3. Read it, edit it if you like, and press **Save**. To leave the description as it is, press **Cancel**.

Orylunex keeps the last 50 old texts of each project. It says so where a text was not kept, such as for the changes you
made before version 0.2.2. AI agents only read the current description, and never the old ones.

If a password was in the description and you delete it, everybody who signs in can still read it in the history. Change
that password.

## Statuses

Each project has its own statuses, up to 12. Change them in the project's **Settings**, under **Statuses**.

![The editor of statuses, with the four categories](images/statuses-light.webp)

Every status belongs to one of four categories. You can name a status as you like, and its category tells Orylunex how
to treat the tasks in it.

| Category        | Meaning                                                                                              | Is the work finished? |
| --------------- | ---------------------------------------------------------------------------------------------------- | --------------------- |
| **Open**        | Not started. A new task gets the first status here                                                   | No                    |
| **In progress** | Someone works on it                                                                                  | No                    |
| **Pending**     | On hold, or waiting for someone outside. It still blocks what waits for it, and can still be overdue | No                    |
| **Done**        | Finished                                                                                             | Yes                   |

For example, a team that checks each other's work adds **Review** and **Testing** to the category In progress. The board
then has a column for each.

Good to know:

- Each category needs at least one status.
- When you delete a status, its tasks move to the first remaining status of the same category. Orylunex says how many
  before you save.
- New projects start with the statuses set in **Settings** → **General**, under **Statuses of new projects**. An admin
  can change them. Projects you already have stay as they are.

## Home

Home is for tasks that you want to write down now and sort into a project later. To move a task from Home into a
project, press **Edit** on its page and choose the project.

You can't move it back. Once a task is in a project, it stays in that project.

## Delete a project

In the project's **Settings**, an admin can delete it. Its tasks and schedules go to the
[trash](tasks.md#delete-and-restore), and any you restore later end up in Home. The description, the statuses, the
reports and the baseline can't be brought back.
