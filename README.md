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

Each project can be seen as a list, a board, a timeline or a calendar. Orylunex also adds work that comes back every
week or month, keeps files and comments with each task, and makes a backup each day.

It is a beta. The changelog lists [what it does](CHANGELOG.md#what-it-does) and its
[known limits](CHANGELOG.md#known-limits).

## Quick start

**1. Install it**, on macOS or Linux:

```bash
curl -LsSf https://github.com/thanhtham010891/orylunex/releases/latest/download/install.sh | sh
```

The script adds the command `orylunex` for your user, without `sudo`. It uses
[uv](https://docs.astral.sh/uv/), a tool that installs Python programs, and asks before it installs that too.

**2. Start it**, and leave this terminal open. Your data is kept in `~/.orylunex`:

```bash
orylunex serve
```

**3. Choose the admin's name and password**, once, in another terminal:

```bash
orylunex account setup
```

**4. Open <http://127.0.0.1:8764>** in your browser and sign in. Then make
[your first plan](https://thanhtham010891.github.io/orylunex/docs/latest/first-plan/), a small example with pictures.

If something does not work, see the
[longer quick start](https://thanhtham010891.github.io/orylunex/docs/latest/quick-start/) or
[Troubleshooting](https://thanhtham010891.github.io/orylunex/docs/latest/troubleshooting/).

> [!WARNING]
> At first, only your own machine can open Orylunex. It has no encryption of its own, so never open its port to the
> internet. [Access from other machines](https://thanhtham010891.github.io/orylunex/docs/latest/network/) shows how to let others in safely.

## AI agents

An AI program such as Claude Code or Claude Desktop can read the tasks, add and update them, and write comments. It only
sees the projects you choose, and has to ask you before it changes a milestone or the description of a project.
[Connect an agent](https://thanhtham010891.github.io/orylunex/docs/latest/ai-agents/) shows how.

A project can also have an orbit, a team of agents that writes its code. You start and stop it on the page Orbit of the
project. **It is an experiment.** It runs for hours without anyone watching, as your own user. Read [Agent team](https://thanhtham010891.github.io/orylunex/docs/latest/agent-team/) before you try it.

## Documentation

| To | Read |
| --- | --- |
| Plan your work | [Projects](https://thanhtham010891.github.io/orylunex/docs/latest/projects/), [Tasks](https://thanhtham010891.github.io/orylunex/docs/latest/tasks/), [Dependencies](https://thanhtham010891.github.io/orylunex/docs/latest/dependencies/), [Timeline](https://thanhtham010891.github.io/orylunex/docs/latest/timeline/) |
| Work with others | [People](https://thanhtham010891.github.io/orylunex/docs/latest/people/), [Access from other machines](https://thanhtham010891.github.io/orylunex/docs/latest/network/) |
| Keep it running without a terminal | [Run in the background](https://thanhtham010891.github.io/orylunex/docs/latest/maintenance/#run-in-the-background) |
| Back up, upgrade or remove it | [Maintenance](https://thanhtham010891.github.io/orylunex/docs/latest/maintenance/) |
| Change a setting | [Configuration](https://thanhtham010891.github.io/orylunex/docs/latest/settings/) |
| Use it from a script | [API](https://thanhtham010891.github.io/orylunex/docs/latest/api/), [Commands](https://thanhtham010891.github.io/orylunex/docs/latest/reference/commands/) |

## Help and code

Ask a question or report a mistake in the [issues](https://github.com/thanhtham010891/orylunex/issues).

Report a security problem as [SECURITY.md](SECURITY.md) says and not in an issue.