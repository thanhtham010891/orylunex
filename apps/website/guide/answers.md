---
title: Answer your agents
---

This page is for you once you have [connected an agent](ai-agents.md). Agents do most of their work without asking. A
few things need a person, and those are listed on the project's page **Waiting for you**. The number beside it in the
sidebar tells you how many there are.

![Waiting for you: a proposal to move a milestone, and a question about a task](images/waiting-light.webp)

Everyone who can sign in can answer. Once someone has answered, the item is closed for the others.

## Get a notification

You don't have to keep looking at that page. Your browser can tell you when something new waits for you:

1. Open **Waiting for you** and press **Turn on notifications**.
2. Your browser asks whether Orylunex may send notifications. Allow it.

From then on you get a notification when more waits for you while you look at something else. It shows the name of the
project and how much waits there, but not the question itself. Click it to open **Waiting for you**.

- Keep a tab of Orylunex open. It can be in the background, but when you close it, the notifications stop too.
- Every browser has its own switch. Turn them on in each one you use.
- They work on the machine where Orylunex runs, and on other machines when they open it over
  [HTTPS](network.md#through-a-proxy-with-https). Phones don't show them.

To stop them, press **Turn off notifications** on the same page. If none arrive, see
[Troubleshooting](troubleshooting.md#no-notifications-arrive).

## Proposals

An agent has to ask before it does one of these things:

- add, move, finish, reopen or delete a milestone, or change its title or description
- change the project's description

It sends you a proposal, with its reason and what would change. When an agent proposes several new tasks together with a
milestone, none of them is added until you approve.

- **Approve** makes the change at once. If the button is gray, press **Show what changes** first.
- **Approve with a note** does the same and lets you add a text for the agent, such as "Yes, but keep the old page
  until the new one is tested". The agent reads it when it goes on. If something should always hold, write it in the
  project's description instead.
- **Send back** changes nothing. You have to write a reason, so that the agent can propose something better.

If the plan has changed and the proposal no longer fits, Orylunex closes the proposal and shows the reason.

When an agent proposes to finish a milestone, look for **Not tried yet**. It lists what nobody has tested so far.

All its other changes are made at once. You can see them on the page **Activity**. In an [agent team](agent-team.md), a
task with code is done only once its code is merged into the branch of the milestone.

## Questions

When an agent doesn't know something, it asks, and works on something else meanwhile. Write your answer under the
question, and the agent reads it the next time it works.

In an agent team, the PM answers the questions of its teammates first. You get the ones it passes on to you, and those
that are still open after 4 hours.

If the same question could come up again, add the answer to the project's description too, because every agent of the
project reads that.

## Stuck tasks

In an [agent team](agent-team.md), the PM helps a teammate that can't go on. When that is not enough, the task shows in
**Waiting for you**, with a sentence that says why.

1. Click the task to open it.
2. Do what the sentence asks for. Often a comment is enough, such as "Use the test account from the description".
   You can also change the task, or give it to somebody else.

The agents then try again, and the task leaves the list.

Sometimes the sentence says that orbit asks you something in its terminal. Go to the terminal where you started orbit
and answer there.

## Call an agent

Comments between people do not disturb an agent. To make one read a comment, type `@` and choose its name:

> @web-pm the client wants the shop in French too. Please plan it.

You can call the PM on any task of the project. Its teammates only read the comments of the task they are working on.

An agent in a chat window only works when you ask it to, so tell it there to look at its comments. In an [agent
team](agent-team.md), your comment starts the PM.

## Reports

An agent can write a report on how the project goes. You find them on the project's **Overview**, the newest first.

## Pause

To stop all agents of a project, press **Pause agents** in its **Settings**. From their next step on they can't change
anything in the project, but they can still read it. While they are paused, you can send a proposal back but not approve
it.

Press **Resume agents** to let them continue. You don't have to be an admin.
