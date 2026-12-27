<div align="center">

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="assets/orylunex-logo-dark.svg">
  <img src="assets/orylunex-logo.svg" alt="Orylunex" height="64">
</picture>

### Plan against real dates. See what holds up the finish.

Self-hosted task and project management, for teams of people and AI agents.

[![License: Apache 2.0](https://img.shields.io/badge/license-Apache_2.0-D22128?logo=apache&logoColor=white)](LICENSE)
[![Python 3.12 or later](https://img.shields.io/badge/python-3.12%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![SQLite](https://img.shields.io/badge/database-SQLite-003B57?logo=sqlite&logoColor=white)](https://sqlite.org/)
[![Model Context Protocol](https://img.shields.io/badge/agents-MCP-5B5BD6?logo=modelcontextprotocol&logoColor=white)](https://modelcontextprotocol.io)
[![Status: beta](https://img.shields.io/badge/status-beta-F59E0B)](CHANGELOG.md)

[Quick start](#quick-start) &nbsp;·&nbsp; [Settings](#settings) &nbsp;·&nbsp;
[AI agents](#ai-agents) &nbsp;·&nbsp; [Changelog](CHANGELOG.md)

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="assets/screenshots/timeline-dark.png">
  <img src="assets/screenshots/timeline-light.png" alt="The timeline of a project: its tasks as bars, the dependencies between them, and the critical path in red" width="920">
</picture>

</div>

Orylunex keeps a plan honest: what is due, what is late, what waits on what, and how many working days remain before
the end. Each project keeps its own workflow, recurring work comes back by itself, and the critical path is counted in
your team's own working days and holidays.

It runs as **one Python process with one SQLite file**. There is nothing else to install or operate.

<table>
  <tr>
    <td width="50%">
      <picture>
        <source media="(prefers-color-scheme: dark)" srcset="assets/screenshots/board-dark.png">
        <img src="assets/screenshots/board-light.png" alt="The board of a project, one column per status">
      </picture>
    </td>
    <td width="50%">
      <picture>
        <source media="(prefers-color-scheme: dark)" srcset="assets/screenshots/task-dark.png">
        <img src="assets/screenshots/task-light.png" alt="A task: its description with steps to tick, comments and properties">
      </picture>
    </td>
  </tr>
  <tr>
    <td align="center"><b>Board</b>: a column for each status of the project</td>
    <td align="center"><b>Task</b>: steps to tick, links, files, comments</td>
  </tr>
</table>

What it does not do yet is in the [changelog](CHANGELOG.md#known-limits).

## Quick start

**1. Install it**, on macOS or Linux:

```bash
curl -LsSf https://github.com/thanhtham010891/orylunex/releases/latest/download/install.sh | sh
```

[The script](install.sh) installs the command `orylunex` for your user, without `sudo`, with
[uv](https://docs.astral.sh/uv/), which brings Python when it is missing. Without uv, it asks before installing it.

**2. Start it**, and leave this terminal open. Ctrl-C stops it, and your data stays in `~/.orylunex`:

```bash
orylunex serve
```

**3. Choose the admin's name and password**, once, in another terminal:

```bash
orylunex account setup
```

**4. Open <http://127.0.0.1:8764>** and sign in. Create a project, add tasks with their dates, link those that wait for
others, and see the plan as a list, a board, a timeline or a calendar. Every day is a working day until you choose
yours in **Settings**.

**5. Invite people**, if you work with others. Only your own machine reaches Orylunex at first. On a private network,
start it at your machine's address there, open it at that address, and make a link for each person in
**Settings → People**:

```bash
orylunex serve --host 192.168.1.20      # then http://192.168.1.20:8764
```

[In the background](#in-the-background), write `host = "192.168.1.20"` in [`config.toml`](#settings) instead, then
`orylunex service restart`. Read [the warning below](#settings) first: passwords cross the network as sent.

**6. Add AI agents**, if you want them: [how](#ai-agents).

<details>
<summary><b>Look around with sample data first</b></summary>

<br>

Four projects with three weeks of history, in a database of their own:

```bash
orylunex --db sample/sample.db sample
orylunex --db sample/sample.db account setup
orylunex --db sample/sample.db serve
```

</details>

### In the background

From version 0.1.1 on, `orylunex service install` runs Orylunex without a terminal, starts it again by itself, and brings
it back after a crash. Stop an `orylunex serve` in a terminal first.

```bash
orylunex service install      # and uninstall: your data stays
orylunex service status       # and start, stop, logs
orylunex service restart      # after a change of config.toml
```

- It reads its [settings](#settings) from `config.toml` only, not from the variables of your terminal.
- **macOS** starts it when you log in, not before.
- **Linux** needs systemd. It starts with the machine when your user may do so; if not, `install` prints the command that
  allows it. Without systemd, and in Docker, use `orylunex serve`.
- It does not run `orylunex mcp --transport http`.

### Later

- **Back up:** `orylunex backup <new file>`, also while it runs. Copy the attachments folder next to the database
  too, and `config.toml` if you made one.
- **Upgrade:** read what changes in the [changelog](CHANGELOG.md) first: a version may ask for steps before it. Then stop
  Orylunex (`orylunex service stop` in the background), run the install command again, and start it
  again: `serve` or `orylunex service start` first, then `orylunex mcp --transport http` if you use it. When a new version changes the database, `serve` first keeps a copy next
  to it, such as `orylunex.schema-24.db`.
- **Remove:** `orylunex service uninstall` if it runs in the background, then `uv tool uninstall orylunex`. Your data
  stays.

<details>
<summary><b>Go back to an older version</b></summary>

<br>

If Orylunex runs [in the background](#in-the-background), run `orylunex service uninstall` first, and
`orylunex service install` at the end. 0.1.0 has no such command, and does not read `config.toml`: start it with
`orylunex serve`, and set the environment variables again.

Stop Orylunex, and the agents that start `orylunex mcp` themselves. Run the `install.sh` of the older version, such as
`https://github.com/thanhtham010891/orylunex/releases/download/v0.1.0/install.sh`. If the new version had changed the
database, the older one refuses to open it. Then, before you start it again:

1. Move `orylunex.db`, and `orylunex.db-wal` and `orylunex.db-shm` if they are there, to another folder.
2. Copy the kept copy to `orylunex.db`; of several, the one that version made its database with: `orylunex.schema-28.db`
   for 0.1.1. If you upgraded from it more than once, the last is the one with the highest number at its end, such as
   `orylunex.schema-28-2.db`. What was done since the upgrade is not in it.

A backup is restored in the same two steps, with its attachments folder in place of the other.

</details>

## Settings

From version 0.1.1 on, set what you want to change in a file `config.toml` in the folder of the database; 0.1.0 reads
only the environment variables below. The file is `~/.orylunex/config.toml` unless you chose another database. Start
Orylunex once first, which makes that folder, then create the file, for example with `nano ~/.orylunex/config.toml`.
Write only the lines you need: the defaults below apply to the rest. Text goes in quotes; numbers, `true` and `false` do
not. To use port 9000, and let attachments take 20 GB:

```toml
port = 9000
max_files_mb = 20480
```

Or set an environment variable. A key of the file is the variable's name after `ORYLUNEX_`, in lowercase. An option such
as `--port` wins over the variable, and the variable over the file. Restart Orylunex after a change
(`orylunex service restart` in the background). `orylunex config`
checks the file, and shows each setting and where it comes from.

| Variable | Default | Meaning |
|---|---|---|
| `ORYLUNEX_DB` | `~/.orylunex/orylunex.db` | the database file; `--db <file>` before a command names another. Not in `config.toml` |
| `ORYLUNEX_FILES` | `attachments/` next to the database | attachment files; in `config.toml`, a relative path starts at its folder |
| `ORYLUNEX_MAX_FILES_MB` | `10240` | megabytes all attachments may take together; `0`: no limit |
| `ORYLUNEX_HOST`, `ORYLUNEX_PORT` | `127.0.0.1`, `8764` | where the server listens |
| `ORYLUNEX_MCP_HOST`, `ORYLUNEX_MCP_PORT` | `127.0.0.1`, `8765` | where `orylunex mcp --transport http` listens |
| `ORYLUNEX_MCP_URL` | none | the address agents reach that server at, such as `http://127.0.0.1:8765`: the web UI then shows an agent's settings over HTTP too |
| `ORYLUNEX_SECURE_COOKIES` | `0` | `1` (`true` in `config.toml`) when people reach the server over HTTPS, through a proxy: their browser then uses nothing but HTTPS for this host name, for a year |
| `ORYLUNEX_TRUSTED_PROXY` | none | the IP address of the proxy right in front of the server: password attempts then count per client, by the address it adds last to `X-Forwarded-For` |
| `ORYLUNEX_ALLOWED_HOSTS` | none | other names and addresses people reach the server by, comma-separated (`["plan.example.com"]` in `config.toml`): needed behind a proxy, and with `--host 0.0.0.0` |
| `ORYLUNEX_FULL_TRACEBACKS` | `0` | `1` (`true` in `config.toml`) logs errors with their messages, which can quote what people wrote; otherwise only their type and place |
| `ORYLUNEX_SCHEDULER_INTERVAL` | `60` | seconds between two passes of the background jobs |
| `ORYLUNEX_SLOW_REQUEST_MS` | `200` | requests that take at least this many milliseconds are logged |
| `ORYLUNEX_READ_CONNECTIONS` | `2` | connections that read the database side by side |

> [!WARNING]
> **Beyond your own machine:** the server has no TLS of its own, and passwords cross the network as sent. Listen on
> another address only on a private network, or stay on `127.0.0.1` behind a proxy that adds HTTPS, with
> `ORYLUNEX_SECURE_COOKIES=1`, the proxy's name in `ORYLUNEX_ALLOWED_HOSTS` and its address in
> `ORYLUNEX_TRUSTED_PROXY`. That proxy must add the address it was reached from to `X-Forwarded-For` (nginx:
> `proxy_add_x_forwarded_for`), or set the header to it: one that passes the client's header on unchanged lets
> each client choose the address its attempts count for. So can any program on the proxy's machine, which reaches
> the server from that address too.

## AI agents

An admin adds an agent in **Settings → Agents**, makes it the project manager (PM) of the projects it may reach, one per
project, and copies its token with the settings for an MCP client. The client then either starts the MCP server itself, or connects to one server
started for many agents:

```bash
orylunex mcp --as <agent id>            # one agent, over stdio, started by its MCP client
orylunex mcp --transport http           # one server for many agents, at http://127.0.0.1:8765/mcp
```

For the second, set `mcp_url = "http://127.0.0.1:8765"` in [`config.toml`](#settings) and restart Orylunex: the settings it shows for an agent then
include those over HTTP.

### A team of agents (experimental)

> [!CAUTION]
> `orylunex orbit` is an experiment. It has been tried on one small Node project only, and its commands, its
> `orbit.toml` and what it does may change in any version. It runs AI agents for hours, unwatched, **as your own user**,
> held back by Claude Code's sandbox. Try it first on a repository you can afford to lose work in, and keep no secret
> there. Windows is not supported. The rest of Orylunex works without it.

What it needs first:

- a project whose description says what to build: its Brief;
- one agent, its project manager. It leads the team, and makes the other agents itself;
- `orylunex mcp --transport http` running beside `serve`;
- Claude Code 2.1.314 or later, logged in with your subscription, and `git` 2.38 or later.

Then, in the project's Settings, **Start orbit** writes `orbit.toml`. On the machine that holds the project's repository,
keep it in `~/.orylunex/orbit/<project code>/`, where orbit keeps its own files too. For a project `SHOP`:

```bash
mkdir -p ~/.orylunex/orbit/SHOP
mv ~/Downloads/orbit.toml ~/.orylunex/orbit/SHOP/
cd ~/.orylunex/orbit/SHOP
chmod 600 orbit.toml         # it holds the lead's token
orylunex orbit               # Ctrl-C stops it
orylunex orbit --status      # what it did and what waits for you
```

It takes the `orbit.toml` of the current folder; `-f <file>` names another.

It runs the team on your Claude Code subscription: one session for the lead, and one with a git branch of its own for each
task. The team decides who does, reviews and tests what; the code of a finished task is merged into the branch of its
milestone, and you merge each milestone yourself. The file's comments name the keys you may add: `setup_runs_scripts`,
`guarded`, `env` and `sandbox` among them.

A file or a run of 0.1.1 or earlier cannot go on. Before you upgrade, follow the steps in the [changelog](CHANGELOG.md):
the work of an unfinished task is only on its own branch. Then write a new file, and copy
your own keys over from the old one.
