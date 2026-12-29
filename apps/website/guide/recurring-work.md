---
title: Recurring work
---

Some work comes back, like a report every Friday or an invoice each month. Make a schedule for it, and Orylunex adds the
task each time. Each of these tasks is called a **run**, and has its own status, steps and files.

## Make a schedule

Press the arrow **▾** beside **Add task** and choose **Schedule**, or press **New schedule** on the page **Schedules**.
Every run starts with the title and the description you write here.

![The form of a new schedule: when it runs, and its next dates](images/schedule-light.webp)

First choose what starts the next run:

| Choose                            | When the next run comes                          | Good for                                    |
| --------------------------------- | ------------------------------------------------ | ------------------------------------------- |
| **On a fixed schedule**           | On its date, whether the last one is done or not | Reports, meetings, invoices                 |
| **After the current one is done** | Once you finish or skip the current one          | Water the plants 3 days after the last time |

With **After the current one is done**, Orylunex counts from the due date of the last run. To count from the day you
finish it, set **Next run counted from** to **The day it is done**.

Then choose how often it comes back, for example every day, every 2 weeks or every month. A fixed schedule can also have
a time of day, and can be written as a [cron expression](https://en.wikipedia.org/wiki/Cron).

Before you save, the form shows the next dates, so you can check them.

On a fixed schedule, a run appears in your lists on its date and not before. If you want to see the work earlier, choose
an earlier date. For invoices that have to go out on the 1st, make a schedule for the 28th. **Starts before its due
date** doesn't make a run appear earlier. It only sets the start date that the run gets.

## Do a run

Runs show in your lists next to other tasks. Mark a run done like any other task. If you won't do it this time, press
the **Skip this run** button in its row of the list.

## When a run is missed

For a fixed schedule, you choose what happens when the next run comes and the last one is still open:

- **It is marked Missed.** There is never more than one open run. This is what happens unless you choose otherwise.
- **It stays open.** Choose this when every run has to be done in the end, as with invoices.

## See how it goes

The page of a schedule shows its next run, its past runs, how many were done in a row, and the share done.

## Change, pause or end

- **Edit** changes the open run and all later ones. An open run keeps its dates, and finished runs keep the text they
  had.
- To change one run only, edit that run. It then no longer follows what you change in the schedule.
- **Pause** stops new runs. When you resume, Orylunex doesn't add the runs you missed during the pause.
- You can also give a schedule an end, either a date or a number of runs.
