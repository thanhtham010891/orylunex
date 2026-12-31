---
title: Maintenance
---

This page is for the person who runs Orylunex. It explains how to keep it running, back it up, upgrade it and remove it.

## Run in the background

`orylunex serve` runs only as long as its terminal is open. To keep Orylunex running, let the system start it. Stop an
`orylunex serve` in a terminal first, then:

```bash
orylunex service install
```

It now starts by itself, and again after a crash.

If you use [`orylunex orbit`](agent-team.md) or have [agents on another
machine](ai-agents.md#an-agent-on-another-machine), you also need the MCP server. AI agents reach Orylunex through it.
If it already runs in a terminal, stop it there first. Then run both in the background:

```bash
orylunex service install --mcp
```

You can also do this later. The web app restarts then, and your data stays as it is.

| Command                      | Does                                                        |
| ---------------------------- | ----------------------------------------------------------- |
| `orylunex service status`    | Shows what runs, and at which address                       |
| `orylunex service restart`   | Restarts it, after a change of `config.toml`                |
| `orylunex service stop`      | Stops it, until you start it, log in or restart the machine |
| `orylunex service start`     | Starts it again                                             |
| `orylunex service logs`      | Shows the last lines of its log                             |
| `orylunex service uninstall` | Removes it from the system. Your data stays                 |

Each of them acts on both the web app and the MCP server, if you have both. To remove only the MCP server, run
`orylunex service uninstall` and then `orylunex service install`.

- On **macOS**, Orylunex starts when you log in. After a restart, nobody can reach it until you do.
- On **Linux**, this needs systemd. Orylunex starts with the machine if your user is allowed to do that. If not,
  `install` prints the command that allows it. Without systemd, and in Docker, use `orylunex serve`.
- It reads its [configuration](settings.md) from `config.toml` only, not from the variables of your terminal.
- In the background, the agents of a project can make 1,000 changes a day. If yours need more, run the MCP server in a
  terminal instead, with `orylunex mcp --transport http --max-changes 3000`. Remove the one in the background first.

## Where your data is

Everything is in one folder, `~/.orylunex`:

| File                                 | Holds                                                                             |
| ------------------------------------ | --------------------------------------------------------------------------------- |
| `orylunex.db`                        | Everything except the attached files, so your projects, tasks, people and history |
| `orylunex.db-wal`, `orylunex.db-shm` | Parts of the database while it is in use. Never delete them                       |
| `attachments/`                       | The files attached to tasks                                                       |
| `backups/`                           | The backups that Orylunex makes each day                                          |
| `orylunex.db.backups`                | Where the backups are, if you chose another folder for them                       |
| `config.toml`                        | Your configuration, if you made one                                               |
| `orylunex.schema-28.db`              | A copy from before an upgrade. The number can be another one                      |
| `orylunex.before-restore-…/`         | Your data from before you restored a backup                                       |

## Back up

Orylunex makes a backup by itself every day while it runs. It holds the database and the attached files. The newest 7
are kept, and older ones are deleted. An admin sees under **Settings**, at **Daily backups**, when the newest was made
and where it is. If something goes wrong, the reason is there too.

The backups are in `~/.orylunex/backups`, so they are on the same disk as your data. If that disk breaks, you lose both.
It is better to keep them on another disk or in a folder that is synced. Create a folder there, then name it in
[`config.toml`](settings.md#backups) and restart Orylunex:

```toml
backups_folder = "/Volumes/My Disk/Orylunex"
```

Good to know:

- Seven copies of the database take seven times its space on the disk.
- The backups are not encrypted. Whoever can open the folder can read everything in them.
- `config.toml` is not in them. Copy it yourself if you made one.
- When that disk is not connected, Orylunex makes no backup and tells you so. It tries again every hour.
- On macOS, the system can stop Orylunex in the background from using iCloud Drive or an external disk. Look at
  **Daily backups** after the restart to see whether it works.
- Something you delete for good is still in the backups until 7 newer ones are made. With `backups_kept = 0` nothing is
  deleted any more, so delete the old backups yourself.
- `orylunex upgrade` and `orylunex restore` make copies of their own. Those stay until you delete them.
- If you use `orylunex orbit` on the same machine, it may stop and ask you to add the folder to `private_paths` in
  `orbit.toml`, so that the agents can't read your backups.
- When you change `backups_folder`, the backups in the old folder stay where they are. Delete them yourself when you no
  longer want them.

### Make one yourself

This makes a copy of the database. The folder is created if it is not there:

```bash
orylunex backup ~/backups/orylunex-2027-03-01.db
```

You can do this while Orylunex runs. The attached files are not in that copy. If you have a folder `attachments`, copy
it as well. Do the same with `config.toml` if you made one:

```bash
cp -R ~/.orylunex/attachments ~/backups/attachments-2027-03-01
```

Don't copy `orylunex.db` by hand while Orylunex runs, because the copy can be incomplete.

## Restore a backup

This puts an older copy of your data back. **You lose everything that was added or changed after that backup was made.**
Your current data is not deleted, so you can change your mind.

1. Stop Orylunex with `orylunex service stop`, or with Ctrl-C in its terminal. If you run `orylunex mcp` in a terminal,
   stop that too. Stop `orylunex orbit` and close the AI agents that use Orylunex. The command refuses while Orylunex or
   `orylunex mcp` runs, but it can't see `orylunex orbit`.
2. List the backups that Orylunex made:

```bash
orylunex restore
```

3. Copy the name of the one you want, and run the command again with it. It looks like this:

```bash
orylunex restore ~/.orylunex/backups/orylunex-3fa92c71b0de/orylunex.daily-2027-03-01.db
```

The newest is at the top. The time on the left is the last change that is in the backup. A daily backup is made at
the start of its day, or when you first start Orylunex on that day. What you did later that day is only in the next
one. The list also shows the copies from before an upgrade and before a restore.

4. Read what it says will change, then type `yes`. Any other answer changes nothing.
5. Start Orylunex again. The command tells you how.

A backup you made yourself works in the same way. If you copied the attached files as well, put that copy in the same
folder as the backup and name it `attachments`, so that the command finds them.

After a restore with this command:

- Everybody signs in again. Invite links and password links that were still open no longer work, so make new ones.
- People you removed since the backup are back, and so are old passwords and old tokens of agents. Look
  through **Settings** → **People** and **Agents**, and take away again what should not be there.
- Tokens you gave to agents since the backup no longer work. Give those agents new ones.
- Tasks in the trash stay there as long as if you had deleted them today.

### Undo a restore

Your data from before the restore is in a new folder in `~/.orylunex`, with a name such as
`orylunex.before-restore-2027-03-02`. To go back to it, stop Orylunex again and restore the database in that folder:

```bash
orylunex restore ~/.orylunex/orylunex.before-restore-2027-03-02/orylunex.db
```

Delete the folder when you are sure that you no longer need it.

### On another computer

If you restore on another computer and use the same `backups_folder` there, Orylunex first refuses to write to it,
because the backups in it are from the old computer. The same happens when you move your data to another folder and have
set `backups_folder`.

- If you no longer use Orylunex in the old place, delete the file that **Daily backups** names in the settings.
- If you still use it there, don't delete that file. Choose another `backups_folder` for the new place.

### Without the command

If you can't run `orylunex restore`, you can do it by hand:

1. Stop Orylunex and everything that uses it.
2. Move `orylunex.db` and the folder `attachments` out of `~/.orylunex`, to another folder. If `orylunex.db-wal` and
   `orylunex.db-shm` are there, move them too.
3. Copy your backup to where they were, with the name of your own folder and the day you want. If you set
   `backups_folder`, use that folder instead of `~/.orylunex/backups`:

```bash
cp ~/.orylunex/backups/orylunex-3fa92c71b0de/orylunex.daily-2027-03-01.db ~/.orylunex/orylunex.db
cp -R ~/.orylunex/backups/orylunex-3fa92c71b0de/files ~/.orylunex/attachments
```

4. Start Orylunex again.

Use the command if you can, because some things are different by hand. Invite links and password links that were open
when the backup was made can work again, so look through **Settings** → **People**. Tasks that were in the trash for too
long are deleted for good when Orylunex starts.

Don't leave the old `attachments` folder where it is in step 2. The second command would put your backup inside it, and
Orylunex wouldn't find the files.

## Upgrade

1. Stop `orylunex orbit`, and `orylunex mcp` if you run it in a terminal. Close the AI agents that use Orylunex. What runs
   in the background can keep running, but stop every `orylunex serve` in a terminal, also one on another database.
2. Run this:

```bash
orylunex upgrade
```

3. It shows the newest version and a link to what changes. Read that, then type `yes`. Any other answer changes nothing.
4. What ran in the background is started again for you. Start the rest yourself, if you use it, in this order:
   `orylunex serve`, `orylunex mcp --transport http`, `orylunex orbit`.

The command downloads the new version and tries it first. Then it stops the service, makes a backup, installs the new
version and starts the service again. If something fails on the way, it says what happened and starts the service again.
At the end it tells you how to go back.

Some versions ask you to do something before you upgrade. The command then says so, and asks if you have done it.

### From version 0.2.1 or older

These versions don't have `orylunex upgrade` yet, so use the install command once more:

1. Read the [changelog](/changelog/) of every version after yours. Some versions ask you to do something first.
   Version 0.2.0 does if you use `orylunex orbit` from 0.1.1 or older.
2. Make a [backup](#make-one-yourself).
3. Stop Orylunex. Stop `orylunex mcp` and `orylunex orbit` too if you use them, and close the AI agents that use
   Orylunex.
4. Run the install command:

```bash
curl -LsSf https://github.com/thanhtham010891/orylunex/releases/latest/download/install.sh | sh
```

5. Start it again with `orylunex service start` or `orylunex serve`. If you use `orylunex mcp --transport http`, start
   that after it.

Some versions change how the database is built. Orylunex then first saves a copy of the old database in the same folder,
with a name such as `orylunex.schema-28.db`.

## Go back to an older version

Sometimes you only have to install the older version again, and you lose nothing. This is the case when you go from
0.2.4 to 0.2.3, 0.2.2, 0.2.1 or 0.2.0. In other cases the newer version has changed how the database is built, and the
older one refuses to open it. You then need the copy from before the upgrade.

If you use `orylunex orbit` and go from 0.2.4 to an older version, let the team finish its tasks first. The
[changelog](/changelog/) of 0.2.4 says what to do when you can't wait for that.

1. If it runs in the background, run `orylunex service uninstall`. Don't skip this when you go back to 0.2.2 or older,
   because those versions can't stop the MCP server in the background. Stop everything else that uses Orylunex, the agents
   too.
2. Versions before 0.2.2 don't know `backups_kept` and `backups_folder`, and don't start while one of them is in
   `config.toml`. If you go back to such a version, take those lines out.
3. Install the older version. For 0.2.1:

```bash
curl -LsSf https://github.com/thanhtham010891/orylunex/releases/download/v0.2.1/install.sh | sh
```

4. Run `orylunex serve`. If it starts, you are done and all your data is there. To run it in the background again, stop
   it with Ctrl-C and run `orylunex service install`. Versions before 0.2.2 make no backups by themselves, so
   [make them yourself](#make-one-yourself).

Go on only if it says that the database was created by a newer version. **With the next steps you lose everything that
was added or changed after the upgrade.**

1. Move `orylunex.db`, and `orylunex.db-wal` and `orylunex.db-shm` if they are there, to another folder.
2. Copy the file that Orylunex saved before the upgrade to `orylunex.db`. For 0.1.0 and 0.1.1 that file is
   `orylunex.schema-28.db`. If you upgraded more than once, take the one with the highest number at its end, such as
   `orylunex.schema-28-2.db`.

```bash
cp ~/.orylunex/orylunex.schema-28.db ~/.orylunex/orylunex.db
```

3. Start Orylunex, or run `orylunex service install` again.

While version 0.2.2 or later is still installed, `orylunex restore` can do the first two of these steps for you. Run it
with the name of that file before you install the older version. Don't start Orylunex in between, because that would
change the database again.

Version 0.1.0 has no `orylunex service` and does not read `config.toml`. Start it with `orylunex serve`, and set the
environment variables again.

## Remove Orylunex

```bash
orylunex service uninstall
uv tool uninstall orylunex
```

If you never set it up to run in the background, skip the first line. Your data stays in `~/.orylunex`. If you no longer
want it, delete that folder yourself.
