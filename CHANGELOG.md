# Changelog

What changes for the people who use Orylunex, the newest version first. Before 1.0, any version may change how things
work; what you must do yourself is said here.

## 0.2.4 (beta)

A security update for those who run `orylunex orbit`: please upgrade. The form of the database is the one of 0.2.3.

- **Orbit keeps the work of its agents further apart from your repository.** Each folder of the team now has a git folder of
  its own, and orbit brings the commits over into your repository. Tasks that are under way go on where they were, with
  their files that are not committed.
- **Orbit checks your repository's git folder once,** at its first start after the upgrade. In a large repository this takes a
  while. If something there is unusual, such as a link that a tool made, orbit names it and asks whether to go on.
- **Orbit looks at the result of a merge too.** When it changes what instructs the agents, you are asked first, as you are for
  the change of a single task.
- **Your personal git settings are closed to the agents:** `~/.gitconfig`, `~/.config/git` and `~/.git-credentials`. If
  `allow_read` in your orbit file names one of them, take it out before you start orbit.
- **What you may notice:** the folders in `<repository>-team` are no longer in `git worktree list`, and what an agent stashed
  before the upgrade is in your repository's `git stash list`. The branch of a task gets its commits when a session ends.
  While you have such a branch checked out, orbit waits until you switch to another one. The folder of a finished task
  stays when it holds a commit or a stash that your repository does not have.
- **Going back to 0.2.3:** finish the tasks under way first, then delete the folder `<repository>-team`. To go back with tasks
  under way, commit what is in the folder of each and bring it over by running
  `git fetch <repository>-team/task-N orylunex/task-N:orylunex/task-N` in your repository before you delete the folder. The
  branches stay. Version 0.2.3 does not install the packages of these tasks again, so run your `setup` command in the new
  folder of each once it is there.

## 0.2.3 (beta)

There is nothing to do before you upgrade. The form of the database is the one of 0.2.2, so you can go back without losing
data.

- **AI agents see images.** An agent now looks at the PNG, JPEG, GIF and WebP images attached to a task, up to 7 MB and
  8,000 pixels on a side, so you can attach a screenshot and no longer describe it in words. Agents are also told to look
  at the files that a task's description and the comments of people name before they start.
- **AI agents read PDF files.** They get the text of an attached PDF page by page, so there's no need to copy it into the
  task. Pictures in the file are not read, and neither are scanned pages without text.
- **Waiting for you shows the tasks agents are stuck on.** Each says why, and it counts in the number beside **Waiting
  for you** and in the notifications of your browser. Write a comment on the task or change it, and the agents try again.
  This works with `orylunex orbit`. A finished task whose code cannot be merged is listed too, and so is one that waits
  for your answer in the terminal of orbit, where you still answer it. For programs: `GET /api/team/stuck` lists them, and
  `GET /api/questions/counts` counts them.
- **Rules by tag.** Write in a project's description what each tag asks of a task, such as `coding`: someone else tries
  it before it is finished. The agents are told to follow the rules of a task's tags, and the PM to tag its tasks. The
  button **Add rules by tag**, where you edit the description, adds examples to start from.
- **The MCP server runs in the background too.** `orylunex service install --mcp` starts it beside the web app, and again
  after a crash or a restart of the machine, so `orylunex orbit` and your agents no longer need a terminal that stays
  open. Stop the one in your terminal first. `orylunex service` then shows, stops, starts and removes both, and
  `orylunex upgrade` stops and starts it for you. Without `--mcp`, only the web app runs in the background, as before. A
  team that needs more than 1,000 changes a day still runs it in a terminal, with `--max-changes`.
- **Tables in the terminal have straight columns.** `orylunex service status`, `orylunex actor list` and `orylunex orbit
  --status` now look like `orylunex config`, and so do the id and token that `orylunex actor add` shows. A script that
  reads their text has to be adapted. The exit code of `service status` is still 1 when something that is installed does
  not run, and now also when it runs and does not answer.
- **Before you go back to 0.2.2 or older,** run `orylunex service uninstall` if the MCP server runs in the background:
  those versions do not know of it, and cannot stop it. Then install the older version and run `orylunex service
  install`.

## 0.2.2 (beta)

The form of the database is the one of 0.2.1, so you can go back to 0.2.1 without losing data. See
[Go back to an older version](https://thanhtham010891.github.io/orylunex/docs/latest/maintenance/#go-back-to-an-older-version).

- **The old text of a project's description.** The **History** tab beside the description now opens what each change
  replaced, with the lines that changed. **Restore the old text** puts it into the editor, and nothing changes until you
  save it. The newest 50 old texts of each project are kept. Those from before this version were never kept, and the tab
  says so. AI agents do not read them. A password that you delete from a description can still be read there by
  everybody who signs in, so change it.
- **A backup each day.** While it runs, Orylunex now copies the database and the attached files once a day into
  `backups/` next to the database, and keeps the newest 7. This is on without any setting. Look at the free space of
  your disk before you upgrade: seven copies of the database take seven times its size, and an attached file that you
  delete stays until no backup has it. In `config.toml`, `backups_folder` puts them on another disk, `backups_kept`
  changes how many there are, and `backups_kept = 0` turns them off. An admin sees in **Settings** when the newest was
  made, and why when one could not be. Older versions refuse a `config.toml` with these two lines.
- **Go back to a backup with one command.** `orylunex restore` lists the backups that Orylunex made by itself, and
  `orylunex restore <file>` puts one in the place of your data, with the attached files that are missing or damaged. It
  refuses while Orylunex runs, checks the backup, says what will be lost, and asks. Your data of before is not deleted:
  it goes into a folder beside the database, and the same command takes you back to it. Everybody signs in again
  afterwards.
- **Upgrade with one command, from this version on.** `orylunex upgrade` finds the newest version, shows where its
  changes are, and asks. It downloads the new version and starts it once on the side while Orylunex still runs. Then it
  stops the service, makes a backup, installs, and starts the service again, also when something fails. It says how to
  go back. It refuses while `orylunex mcp` or an `orylunex serve` in a terminal uses the same database, and while
  `orylunex orbit` runs. To come to this version, run the install command as before.
- **Approve with a note.** Beside **Approve** on **Waiting for you**, a second button takes a text for the agent, such
  as what to look out for in this work. The agent reads it with your approval. It counts for this time only: what should
  always hold belongs in the project's description.
- **Long comments.** The box of a comment grows with its text, as the editor of a description does, and a comment of a
  person takes 50,000 characters instead of 10,000. A PM reads the comments of people in full. Until now it saw the
  first 2,000 characters of each.
- `orylunex orbit` does not start, and stops, while its sessions could read the backups in `backups_folder`: it says
  what to add to `orbit.toml`. A file that Start orbit writes from now on names them already. Restart `orylunex mcp
  --transport http` after the upgrade too: one of an older version does not tell the runner.

## 0.2.1 (beta)

There is nothing to do before you upgrade. The form of the database is the one of 0.2.0.

- **Notifications of your browser when something waits for you.** Turn them on with the button on **Waiting for you**,
  in each browser you use. One comes when more waits for you while you look elsewhere, with the name of the project, or
  Home, and how much waits, never the question itself. Press it to open Waiting for you. They need an open tab of
  Orylunex, and `https` or `127.0.0.1`.
- Fixed: the number in the title of a tab you do not look at stayed as it was. It now follows what waits.

## 0.2.0 (beta)

The form of the database changes: 0.1.1 cannot open it afterwards.

**Read this before you upgrade a team of agents.** The upgrade of the database cannot be undone. `orylunex serve` keeps a
copy of the file from before it, as always. To go back, follow
[Go back to an older version](https://thanhtham010891.github.io/orylunex/docs/latest/maintenance/#go-back-to-an-older-version), all of its steps: what was done since is then lost.

Before the upgrade, if you use `orylunex orbit`:

1. Let the team finish the tasks it has begun, as far as you can, then stop it (Ctrl-C). Look that `git --version` says
   2.38 or later.
2. Look for work that is in no milestone yet: a task that was not merged has its commits only on its own branch
   `orylunex/task-…`, and files that are not committed only in its worktree. Look at `git branch --no-merged main` (with
   your base branch in place of `main`) and at `git status` in each folder of `git worktree list`. Commit what you need, and keep each such
   branch under another name.
3. Merge the branches `orylunex/m-…` you want to keep. Then remove the worktrees of the team (`git worktree remove`) and
   delete the branches `orylunex/…`.

After it:

1. Look at **Team** in the settings of each project: how many teammates its PM may have, and on which models. It is 4,
   or as many as the project had at work, up to 20, on `sonnet` and `haiku`; agents that ran on `opus` are on `sonnet` now.
2. A project without a PM has nobody who works: make an agent its PM.
3. Keep the old orbit file under another name, write a new one from Start orbit, and copy over the keys you had added,
   such as `guarded`, `env` and `[limits]`. `allowed_tools` is one list for all teammates now, and `merge_status` is gone.
   `orylunex orbit` says what else of the old run is in the way.
4. If you start `orylunex mcp` with `--max-changes`, choose the number again: it now counts for the whole project.

What changed:

- **A project manager forms its own team.** An admin adds only the PM of a project; the PM makes its teammates, each with
  what it is for and a model, within the limits you set in the project's settings.
- **The roles `developer`, `tester` and `viewer` are gone.** Developers and testers become teammates of their project, on
  the model `sonnet`; viewers are members no longer, and only a PM can take their place. PMs, names and history stay. A
  task assigned to a viewer stays so: give it to someone else. A PM has no specialty any more.
- **The token of an agent opens only the projects where it is the PM.** Teammates work through `orylunex orbit` only: an
  agent you ran by hand as a developer or a tester reaches no project any more.
- **Some decisions of a PM wait for you**, in Waiting for you and on the task: a milestone made, changed, closed or
  trashed, or the description of the project changed. Closing a task with code waits for the merge of that code. You
  approve, or send back with a reason. A milestone to close says what of it nobody has tried yet.
- `orylunex orbit` runs one PM and the teammates it makes. **Write the orbit file again** from Start orbit: a file of
  before is refused, and says so. It works for a project from one repository at a time, and refuses partial clones,
  reftable and git filters that run a file of the repository a session could change.
- Start orbit asks for the folder of another Claude Code login (`claude_config_dir`), which was only a comment in the file.
- **A PM acts on a comment only when it calls the PM.** Typing `@` in a comment offers the agents it can call by name. Any
  other comment does not start the PM, and `my_work` has no `comments_on_yours` any more, nor `has_work` the reason
  `commented`.
- The daily limit of changes is counted per project, for all its agents together: 1,000 a day, where each agent had 200.
- `orylunex actor add` and `set`: `--in 3` makes the agent the PM of project 3. `--in 3:developer:frontend` is refused.
- The unfinished tasks of an agent you take out of a project go to its PM, or to nobody when it has none.
- JSON API: `role` is `pm` or `teammate`, and `specialty` is no longer taken when an admin sets an agent's projects.
  `POST /api/projects/{id}/orbit-file` takes the `lead` only, no `agents` nor `merge_status`, and
  `GET /api/questions/counts` counts the proposals that wait for a person too. The `step` of an agent's session is `lead`
  or `work`. An agent has `made_by_project`.
- MCP: the ready-made requests of a developer and a tester, and the header `X-Orylunex-Task`, are gone.

## 0.1.1 (beta)

- **Settings in a file:** `config.toml`, in the folder of the database, takes the place of the environment variables you
  choose to put there ([Configuration](https://thanhtham010891.github.io/orylunex/docs/latest/settings/)). Variables work as before and win over the file.
  A `config.toml` that is already in that folder for something else now stops Orylunex: move one of the two.
- **`orylunex service`** runs Orylunex in the background, with launchd on macOS and systemd on Linux: `install`, `status`,
  `start`, `stop`, `restart`, `logs` and `uninstall` ([how](https://thanhtham010891.github.io/orylunex/docs/latest/maintenance/#run-in-the-background)).
- `orylunex config` shows each setting and where it comes from, and checks the file.
- A port in `ORYLUNEX_PORT` or `ORYLUNEX_MCP_PORT` that cannot be one stops only the commands that need it, no longer
  `orylunex backup` and the others.
- A database is served once also when a second `orylunex serve` reaches it through a symbolic link. A server of 0.1.0
  started through such a link is not seen: stop it before you upgrade.
- `orylunex serve` stops when the database is a link to a drive or folder that is not there, and makes no new one.
- `orylunex[mcp]` installs from PyPI on Macs with an Intel processor, without a compiler.
- `orylunex account setup` prints the address the server listens on, no longer always `127.0.0.1`.
- With a database opened through a link, the settings shown for an agent name the link, so that the agent finds the same
  attachments as the server.

The form of the database is the one of 0.1.0.

## 0.1.0 (beta)

The first public version.

### What it does

- **Tasks and milestones** with priority, dates and times, tags, steps to tick, attachments, a full history and a trash.
- **Projects** with statuses of their own, inside four fixed categories.
- **Planning** in your working days and holidays: dependencies, the critical path, moving the tasks that follow a late
  one, and a baseline.
- **Schedules** for recurring work, and tasks on hold that come back by themselves.
- **List, Board, Timeline and Calendar** views, in a light and a dark theme.
- **People** who join by an invite link, as an admin or a member. Only an admin manages people and agents, changes the
  organization's settings, deletes projects and empties the trash.
- **AI agents** over MCP, each with a role in the projects you add it to, and nothing outside them.
- **Your data in one place**: `~/.orylunex/orylunex.db`, with the attachments next to it, or the file you name with
  `--db` or `ORYLUNEX_DB`.
- **Backups**: `orylunex backup` copies the database while the server runs, and `serve` keeps a copy before a new
  version changes it.

### Experimental

- **`orylunex orbit`**, a team of AI agents that works through a project on your Claude Code subscription. It has been
  tried on one small Node project only, and may change in any version. Read
  [what to know first](https://thanhtham010891.github.io/orylunex/docs/latest/agent-team/).

### Known limits

- No permissions per project: every member sees every project and can change its tasks.
- No TLS of its own: see [Access from other machines](https://thanhtham010891.github.io/orylunex/docs/latest/network/).
- No email, sign-in with another provider, time tracking or mobile apps.
- It runs on macOS and Linux, not on Windows.
