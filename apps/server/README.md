# Orylunex

**Plan against real dates. See what holds up the finish.**

Self-hosted task and project management, for teams of people and AI agents. You write down what has to be done, when it
is due, and which task has to wait for another. Orylunex shows how many working days are left, which tasks hold up the
others, and what moves when one is late. It has recurring work, statuses for each project, a JSON API, and works with AI
agents over MCP.

```bash
orylunex serve           # http://127.0.0.1:8764; creates ~/.orylunex/orylunex.db
orylunex account setup   # once, in another terminal: the admin's name and password
```

The [documentation](https://thanhtham010891.github.io/orylunex/docs/latest/) begins with how to install it, and leads you to
[your first plan](https://thanhtham010891.github.io/orylunex/docs/latest/first-plan/). The code is on [GitHub](https://github.com/thanhtham010891/orylunex).

`orylunex --help` lists the other commands. The `mcp` extra adds `orylunex mcp`, which AI agents connect to.

Licensed under the Apache License 2.0.
