<div align="center">

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="assets/orylunex-logo-dark.svg">
  <img src="assets/orylunex-logo.svg" alt="Orylunex" height="64">
</picture>

### Plan against real dates. See what holds up the finish.

Self-hosted task and project management, for teams of people and AI agents.

[![PyPI](https://img.shields.io/pypi/v/orylunex?label=PyPI&logo=pypi&logoColor=white&color=3775A9)](https://pypi.org/project/orylunex/)
[![License: Apache 2.0](https://img.shields.io/badge/license-Apache_2.0-D22128?logo=apache&logoColor=white)](LICENSE)
[![Python 3.12 or later](https://img.shields.io/badge/python-3.12%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![SQLite](https://img.shields.io/badge/database-SQLite-003B57?logo=sqlite&logoColor=white)](https://sqlite.org/)
[![Model Context Protocol](https://img.shields.io/badge/agents-MCP-5B5BD6?logo=modelcontextprotocol&logoColor=white)](https://modelcontextprotocol.io)
[![Status: beta](https://img.shields.io/badge/status-beta-F59E0B)](CHANGELOG.md)

**[Website](https://thanhtham010891.github.io/orylunex/)** &nbsp;·&nbsp; **[Documentation](https://thanhtham010891.github.io/orylunex/docs/latest/)** &nbsp;·&nbsp;
[Quick start](#quick-start) &nbsp;·&nbsp; [Changelog](CHANGELOG.md)

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="assets/screenshots/timeline-dark.png">
  <img src="assets/screenshots/timeline-light.png" alt="The timeline of a project: its tasks as bars, the dependencies between them, and the critical path in red" width="920">
</picture>

</div>

You write down what has to be done, when it is due, and which task has to wait for another. From that, Orylunex works
out what a to-do list can't tell you:

- **Will we finish on time?** You see how many working days of work are left, counted in your own working days and
  holidays.
- **What is holding us up?** You see which tasks delay the whole project if they run late, and which ones can wait.
- **What if this task is late?** When you change a date, Orylunex offers to move the tasks that come after it.

It runs on your own machine as one program, and keeps your data in one folder there. You don't need an account with
anyone.

**New here?** Install it with the [quick start](#quick-start) below, then follow
[Your first plan](https://thanhtham010891.github.io/orylunex/docs/latest/first-plan/). It is a small example, step by step, with pictures.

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

Orylunex is a beta. The changelog lists its [known limits](CHANGELOG.md#known-limits).

## Quick start

**1. Install it**, on macOS or Linux:

```bash
curl -LsSf https://github.com/thanhtham010891/orylunex/releases/latest/download/install.sh | sh
```

[The script](install.sh) adds the command `orylunex` for your user, without `sudo`. It uses
[uv](https://docs.astral.sh/uv/), a tool that installs Python programs. If you don't have uv, the script asks before it
installs it. If the terminal then answers "command not found", run `uv tool update-shell` and open a new terminal.

**2. Start it**, and leave this terminal open. Ctrl-C stops it, and your data stays in `~/.orylunex`:

```bash
orylunex serve
```

**3. Choose the admin's name and password**, once, in another terminal:

```bash
orylunex account setup
```

**4. Open <http://127.0.0.1:8764>** in your browser and sign in. This address only works on your own machine. First go to
**Settings → General** and set your **Working days**, because until then Saturday and Sunday count as working days too.
Then make [your first plan](https://thanhtham010891.github.io/orylunex/docs/latest/first-plan/).

**5. Invite people**, if you work with others. At first, only your own machine can open Orylunex. On a private network,
start it with the address of your machine, and open it at that address. Then make a link for each person in
**Settings → People**. [Access from other machines](https://thanhtham010891.github.io/orylunex/docs/latest/network/) explains it, also for a server on the internet.

```bash
orylunex serve --host 192.168.1.20      # then http://192.168.1.20:8764
```

[In the background](#in-the-background), write `host = "192.168.1.20"` in [`config.toml`](#settings) instead, then
`orylunex service restart`. Read [the warning below](#settings) first: passwords cross the network as sent.

**6. Add AI agents**, if you want them. [Connect an agent](https://thanhtham010891.github.io/orylunex/docs/latest/ai-agents/) shows how.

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

[Maintenance](https://thanhtham010891.github.io/orylunex/docs/latest/maintenance/) explains this part and the next, with all commands.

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

- **Back up:** Orylunex makes a backup each day while it runs, of the database and the attached files, and keeps the
  newest 7 in `backups/` next to the database. An admin sees in **Settings** how that goes. They are on the same disk as
  your data, and not encrypted: name a folder on another disk with
  [`backups_folder`](https://thanhtham010891.github.io/orylunex/docs/latest/maintenance/#back-up). `config.toml` is not
  in them. For one more copy of the database alone, also while it runs: `orylunex backup <new file>`.
- **Go back to a backup:** stop Orylunex and the agents that use it, then run `orylunex restore`. It lists the backups that
  Orylunex made by itself, and `orylunex restore <file>` puts one in the place of your data, after a question. Your data
  of before is kept in a folder beside the database.
- **Upgrade:** run `orylunex upgrade`. It shows where to read what changes, asks, makes a backup, and starts the service
  again. Stop `orylunex mcp`, `orylunex orbit` and each `orylunex serve` in a terminal first, also those on another
  database. Before 0.2.2 there is no such
  command. By hand: read the [changelog](CHANGELOG.md) first, as a version may ask for steps before it. Then stop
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

Versions before 0.2.2 refuse `backups_kept` and `backups_folder`: take them out of `config.toml` first.

If 0.2.2 or later is still installed, `orylunex restore <file>` can do these two steps for you. Run it before you install
the older version, and don't start Orylunex in between, as that would upgrade the database again.

</details>

## Settings

You don't have to change any setting to use Orylunex. [Configuration](https://thanhtham010891.github.io/orylunex/docs/latest/settings/) explains them one by one.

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
| `ORYLUNEX_BACKUPS_KEPT` | `7` | how many daily backups are kept; `0`: none is made |
| `ORYLUNEX_BACKUPS_FOLDER` | `backups/` next to the database | where they go: a folder that exists; in `config.toml`, a relative path starts at its folder |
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

You can let an AI program such as Claude Code or Claude Desktop work on your plan. It reads the tasks, adds and updates
them, and writes comments. It has to ask you before it changes a milestone or the description of a project.
[Connect an agent](https://thanhtham010891.github.io/orylunex/docs/latest/ai-agents/) shows how, step by step.

In short, an admin adds the agent in **Settings → Agents** and chooses its projects. It becomes the project manager (PM)
of each, and a project can have only one. Then copy its token and the settings into the AI program. That program either
starts the MCP server itself, or connects to one server that you start for many agents:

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
