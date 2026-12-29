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

| Command                      | Does                                                        |
| ---------------------------- | ----------------------------------------------------------- |
| `orylunex service status`    | Says whether it runs, and at which address                  |
| `orylunex service restart`   | Restarts it, after a change of `config.toml`                |
| `orylunex service stop`      | Stops it, until you start it, log in or restart the machine |
| `orylunex service start`     | Starts it again                                             |
| `orylunex service logs`      | Shows the last 100 lines of its log                         |
| `orylunex service uninstall` | Removes it from the system. Your data stays                 |

- On **macOS**, Orylunex starts when you log in. After a restart, nobody can reach it until you do.
- On **Linux**, this needs systemd. Orylunex starts with the machine if your user is allowed to do that. If not,
  `install` prints the command that allows it. Without systemd, and in Docker, use `orylunex serve`.
- It reads its [configuration](settings.md) from `config.toml` only, not from the variables of your terminal.
- It does not run `orylunex mcp --transport http`. If you use that server, start it yourself in a terminal.

## Where your data is

Everything is in one folder, `~/.orylunex`:

| File                                 | Holds                                                                             |
| ------------------------------------ | --------------------------------------------------------------------------------- |
| `orylunex.db`                        | Everything except the attached files, so your projects, tasks, people and history |
| `orylunex.db-wal`, `orylunex.db-shm` | Parts of the database while it is in use. Never delete them                       |
| `attachments/`                       | The files attached to tasks                                                       |
| `config.toml`                        | Your configuration, if you made one                                               |

## Back up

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

1. Stop Orylunex: `orylunex service stop`, or Ctrl-C in its terminal. Stop the agents that use it too.
2. Move `orylunex.db` and the folder `attachments` out of `~/.orylunex`, to another folder. If `orylunex.db-wal` and
   `orylunex.db-shm` are there, move them too. Keep all of them until you are sure that the restored data is right.
3. Copy your backup to where they were:

```bash
cp ~/backups/orylunex-2027-03-01.db ~/.orylunex/orylunex.db
cp -R ~/backups/attachments-2027-03-01 ~/.orylunex/attachments
```

4. Start Orylunex again.

Don't skip the old `attachments` folder in step 2. If it is still there, the second command puts your backup inside it,
and Orylunex doesn't find the files.

## Upgrade

1. Read what changes in the [changelog](/changelog/). Some versions ask you to do something first.
2. Make a [backup](#back-up).
3. Stop Orylunex.
4. Run the install command again:

```bash
curl -LsSf https://github.com/thanhtham010891/orylunex/releases/latest/download/install.sh | sh
```

5. Start it again: `orylunex service start`, or `orylunex serve`. If you use `orylunex mcp --transport http`, start that
   after it.

Some versions change how the database is built. Orylunex then first saves a copy of the old database in the same folder,
with a name such as `orylunex.schema-28.db`.

## Go back to an older version

An older version refuses to open a database that a newer one has changed. To go back, you need the copy from before the
upgrade. **You lose everything that was added or changed after the upgrade.**

1. If it runs in the background, run `orylunex service uninstall`. Stop everything else that uses Orylunex, the agents
   too.
2. Install the older version. For 0.1.1:

```bash
curl -LsSf https://github.com/thanhtham010891/orylunex/releases/download/v0.1.1/install.sh | sh
```

3. Move `orylunex.db`, and `orylunex.db-wal` and `orylunex.db-shm` if they are there, to another folder.
4. Copy the file that Orylunex saved before the upgrade to `orylunex.db`. For 0.1.1 that file is
   `orylunex.schema-28.db`. If you upgraded more than once, take the one with the highest number at its end, such as
   `orylunex.schema-28-2.db`.
5. Start Orylunex, or run `orylunex service install` again.

Version 0.1.0 has no `orylunex service` and does not read `config.toml`. Start it with `orylunex serve`, and set the
environment variables again.

## Remove Orylunex

```bash
orylunex service uninstall
uv tool uninstall orylunex
```

If you never set it up to run in the background, skip the first line. Your data stays in `~/.orylunex`. If you no longer
want it, delete that folder yourself.
