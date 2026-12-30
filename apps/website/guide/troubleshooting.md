---
title: Troubleshooting
---

## "command not found: orylunex"

Your terminal doesn't know the folder where the command is. Run `uv tool update-shell`, then open a new terminal. If it
does not know `uv` either, install Orylunex again. The last lines of the installer show the full path of the command.

## "Address already in use"

Something else uses port 8764, most often Orylunex itself, in another terminal or in the background. Look with `orylunex
service status`. If it is Orylunex, use the one that runs, or stop it first. If another program has the port, choose a
different one for Orylunex:

```bash
orylunex serve --port 9000
```

## "Orylunex serves … already"

Two servers cannot use one database. Stop the other one: Ctrl-C in its terminal, or `orylunex service stop`.

## The page says "Orylunex has no admin yet"

Run `orylunex account setup` on the machine where Orylunex runs. The page goes on by itself.

If you had an account before, Orylunex is using **another database**. `orylunex config` shows which file on its first
line. If you started with `--db`, use the same `--db` again.

## I forgot my password

On the machine where Orylunex runs, with your own name:

```bash
orylunex account password alice
```

If there is no admin left, run `orylunex account admin alice` to make alice an admin.

## "Too many attempts from this address"

Ten wrong passwords came from one address within a minute. Wait a minute and try again.

## Another machine cannot open it

- Is `host` set to the address of the machine on the network? See [Access from other machines](network.md).
- Does the firewall of the machine let port 8764 through?
- If you use a proxy, is the name in `allowed_hosts`?

## No notifications arrive

- Is a tab of Orylunex still open? Without one, nothing can tell you.
- Were you looking at Orylunex at that moment? Then no notification comes, because the number beside **Waiting for you**
  already shows it.
- Does **Waiting for you** still say **Turn on notifications**? Then they are off in this browser. If pressing the button
  shows an error, allow notifications for this site in the settings of the browser.
- Does your system let the browser show them? On a Mac, open **System Settings** → **Notifications**, choose your
  browser and turn on **Allow notifications**. Also check that no Focus is on.

## An agent cannot connect

- **"Unknown agent id or wrong token".** Look at the agent in **Settings** → **Agents**. If it is disabled, choose
  **Enable** in its **⋯** menu. Otherwise the token was replaced or not copied completely, so give the agent a new one.
- **An agent on another machine gets no answer.** If Orylunex runs in the background, run `orylunex service status` on
  its machine. The line **MCP server** says whether it runs, and below the table you read what to type if it doesn't. If
  you started it in a terminal, check that this terminal is still open.
- **The agent does not find the command.** Use the full path of `orylunex` in its settings. `which orylunex` shows it.
- **It connects but sees no project.** No project has this agent as its project manager. Use **Edit projects** in
  **Settings** → **Agents**.
- **It can read but not change anything.** The project's agents may be paused. Look in the project's **Settings**. They
  may also have made their 1,000 changes for today.

## A task cannot be marked done

It waits for another one. Its **Links** tab shows which, under **Blocked by**. Finish that task first, or remove the
link.

## The critical path is not what I expect

- A task without a due date is not counted.
- If your tasks are not [linked](dependencies.md), there is no chain, and only the longest task is marked **Longest**.
- Every day counts as a working day until you choose yours in **Settings** → **General**.

## Something else

Look at the log with `orylunex service logs`, or in the terminal of `orylunex serve`. Then open an [issue on
GitHub](https://github.com/thanhtham010891/orylunex/issues), with your version from `orylunex --version` and what you
did before it happened. Read the log before you post it, and take out what is private. For a security problem, see
[Security](/security/) instead.
