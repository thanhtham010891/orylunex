# Orylunex

**Plan against real dates. See what holds up the finish.**

Task and project management for teams that plan their work against dates: tasks, projects with their own statuses,
recurring work, dependencies, a timeline with the critical path, and AI agents over MCP. A web app and a JSON API in one
Python process, with the data in one SQLite file.

```bash
orylunex serve           # http://127.0.0.1:8764; creates ~/.orylunex/orylunex.db
orylunex account setup   # once, in another terminal: the admin's name and password
```

How to install it, with screenshots and the settings: <https://github.com/thanhtham010891/orylunex>.

`orylunex --help` lists the other commands. The `mcp` extra adds `orylunex mcp`, which AI agents connect to.

Licensed under the Apache License 2.0.
