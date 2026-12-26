# Changelog

What changes for the people who use Orylunex, the newest version first. Before 1.0, any version may change how things
work; what you must do yourself is said here.

## 0.1.1 (beta)

- **Settings in a file:** `config.toml`, in the folder of the database, takes the place of the environment variables you
  choose to put there ([Settings](README.md#settings)). Variables work as before and win over the file.
  A `config.toml` that is already in that folder for something else now stops Orylunex: move one of the two.
- **`orylunex service`** runs Orylunex in the background, with launchd on macOS and systemd on Linux: `install`, `status`,
  `start`, `stop`, `restart`, `logs` and `uninstall` ([how](README.md#in-the-background)).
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
  [what to know first](README.md#a-team-of-agents-experimental).

### Known limits

- No permissions per project: every member sees every project and can change its tasks.
- No TLS of its own: see the warning in the [README](README.md#settings).
- No email, notifications, sign-in with another provider, time tracking or mobile apps.
- It has been used on macOS. On Linux (Debian 12) it installs from the source and starts, and the server's
  tests pass. Windows is not tried yet, and `orylunex orbit` does not support it.
