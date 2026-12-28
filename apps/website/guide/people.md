---
title: People
---

Read this page when you want to work with others. It explains what they may do, how to invite them, and what to do when
someone leaves.

## Admins and members

|                                                      | Member | Admin |
| ---------------------------------------------------- | ------ | ----- |
| Create and change projects, tasks and schedules      | Yes    | Yes   |
| Answer agents, approve what they propose, pause them | Yes    | Yes   |
| Restore from the trash                               | Yes    | Yes   |
| Invite and manage people                             |        | Yes   |
| Add AI agents and start their team                   |        | Yes   |
| Change the settings that apply to all projects       |        | Yes   |
| Delete projects, and empty the trash                 |        | Yes   |

:::caution
There are no permissions for single projects. Everyone who signs in sees every project and can change its tasks. Invite
only people you trust with all of them.
:::

## Invite someone

At first, only your own machine reaches Orylunex. Before you invite people, [let their machines reach it](network.md).

1. Open Orylunex at the address that the others will use, not at `127.0.0.1`. The link starts with the address you are
   on.
2. Go to **Settings** → **People** and press **Invite**.
3. Copy the link and send it yourself. Orylunex sends no email.
4. The person opens it, chooses a name and a password, and is in, as a member.

A link works once, within 7 days, and is shown only once. If it is lost, withdraw it and make another.

To make someone an admin, open the **⋯** menu beside their name. It helps to have two admins, in case one is away.

## Someone forgot their password

- **A member:** an admin makes a new password link from the **⋯** menu beside their name. It works once, within 24
  hours.
- **An admin:** on the machine where Orylunex runs, use the command line:

```bash
orylunex account password alice
```

## Someone leaves

**Disable** them in the **⋯** menu. They are signed out everywhere at once and cannot sign in again. Their name stays in
the history and on their tasks, until you give those to someone else. **Enable** in the same menu lets them in again.

If the person was ever an admin, they may still know the tokens of your agents. Orylunex doesn't record who added an
agent, so give a [new token](ai-agents.md#add-one) to every agent whose token they may have seen. Do the same when you
make an admin a member again.

## Your own account

**Settings** → **Account** changes your password and signs you out. You stay signed in for 14 days.
