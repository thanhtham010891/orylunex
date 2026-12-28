---
title: Your first plan
---

In this example you plan a small website. Someone writes the texts, someone designs the pages, then the site is built
and goes live. It takes about ten minutes, and at the end you'll know which of these tasks to worry about.

The dates below are in March 2027, and every day counts as a working day. If you set your working days to Monday to
Friday, you will see other numbers, because March 6 and 7 are a weekend. The critical path in step 4 is then 7 days, for
example. The steps are the same.

## 1. Make a project

In the sidebar, press **+** beside **Projects**. Name it `New website` and press **Create project**.

The project starts with four statuses: To do, In progress, On hold and Done. You can [change them](projects.md#statuses)
later.

## 2. Add the tasks

Press **Add task**, fill in the title and the two dates, and create the task. Its own page opens. To go back for the
next one, click **New website** in the sidebar. Make these three tasks:

| Title            | Start | Due   |
| ---------------- | ----- | ----- |
| Write the texts  | Mar 1 | Mar 3 |
| Design the pages | Mar 1 | Mar 4 |
| Build the site   | Mar 5 | Mar 9 |

Then add the launch date. Press the arrow **▾** beside **Add task**, choose **Milestone**, and make `Website goes live`
with the **Date** Mar 10.

## 3. Say what waits for what

The site cannot be built before the texts and the design are there. In Orylunex, a task that has to be done first is
called a **blocker**.

1. Open **Build the site** and go to its **Links** tab.
2. Press **Add blocker** and choose **Write the texts**.
3. Press **Add blocker** again and choose **Design the pages**.
4. Open **Website goes live** and add **Build the site** as its blocker.

"Build the site" now says **Blocked**. You cannot mark it done until both of its blockers are.

## 4. Look at the timeline

Go back to the project and choose the **Timeline** tab.

![The timeline of the example: Design the pages and Build the site are critical](images/first-plan-light.webp)

At the top, **Critical path** says **9 days**, which is four days of design and five of building. Those are the two
tasks in red. If either of them takes a day longer, the website goes live a day later.

"Write the texts" is not red. The label **1d slack** beside it means that it can finish one day late without delaying
anything.

## 5. Make something late

The design needs two more days. Open **Design the pages** and change its due date from Mar 4 to Mar 6. Orylunex asks:

![A dialog offers to move the two tasks that follow by two working days, with their dates before and after](images/followers-light.webp)

Press **Move 2 tasks**. The building and the launch both move by two days, and the site now goes live on Mar 12. If you
press **Keep their dates** instead, only the design changes.

## What to take from this

If you want this website to be ready sooner, help with the design or the building. Finishing the texts early won't
change the launch date.

You can now read more about [projects and their statuses](projects.md), or about the [timeline](timeline.md).
