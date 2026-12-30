---
title: Connect an agent
---

You can let an AI program such as Claude Code or Claude Desktop work on your plan. It reads the tasks, adds and updates
them, and writes comments. You keep talking to it in its own window, and see the results in Orylunex. We call such a
program an agent.

Any program that supports [MCP](https://modelcontextprotocol.io), a common way to give tools to AI programs, can be an
agent.

## What an agent may do

- It becomes the **project manager** (PM) of the projects you choose, and can't see any other project. Each project can
  have only one PM.
- It can add tasks, change them, link them, and finish them.
- It **cannot** change a milestone or the description of the project by itself. It [proposes the change](answers.md),
  and a person approves it.
- All agents of a project together can make up to 1,000 changes a day in it.

## Add one

1. Go to **Settings** → **Agents** and press **Add agent**. Only an admin can.
2. Give it a name, such as `web-pm`. Press **Add a project** and choose the project it will work in. Without a project,
   the agent sees nothing.
3. Orylunex shows its **token** and the settings for its program. Copy them now, because you won't see the token again.

:::caution
The token is the agent's password. Whoever has it can change the agent's projects. If someone else may have seen it,
choose **New token** in the **⋯** menu beside the agent. The old one stops working at once.
:::

## Give it the settings

The settings look like this. Copy yours from Orylunex, as they hold the right paths for your machine:

```json
{
  "mcpServers": {
    "orylunex": {
      "command": "/Users/me/.local/bin/orylunex",
      "args": ["--db", "/Users/me/.orylunex/orylunex.db", "mcp", "--as", "act_7f3k9q2x"],
      "env": { "ORYLUNEX_TOKEN": "oryl_…" }
    }
  }
}
```

- **Claude Desktop:** Settings → Developer → Edit config, then paste them into the file. Start Claude again.
- **Claude Code:** put them in a file `.mcp.json` in the folder you work in. Keep that file out of git, as it holds the
  token.
- **Another program:** look for "MCP servers" in its documentation. Most take the same form.

## Try it

Ask the agent something about the plan:

> What is overdue in my project, and which tasks could delay it?

Then ask it to change something:

> Add a task "Check the site on an old phone", due next Friday, and make the launch wait for it.

The agent can link a new task to a milestone by itself. If it wants to move the milestone, it has to ask you.

If it says that it cannot reach Orylunex, see [Troubleshooting](troubleshooting.md#an-agent-cannot-connect).

## An agent on another machine

The settings above only work on the machine where Orylunex runs. Agents on other machines need the MCP server of
Orylunex, which runs next to the web app.

1. Add these two lines to [`config.toml`](settings.md), with the address of your own machine:

```toml
mcp_host = "192.168.1.20"
mcp_url = "http://192.168.1.20:8765"
```

2. Run Orylunex and the MCP server [in the background](maintenance.md#run-in-the-background). If one of them already runs
   in a terminal, stop it there first. This command also restarts them if they are in the background already:

```bash
orylunex service install --mcp
```

3. Do you prefer terminals? Then restart `orylunex serve`, run `orylunex mcp --transport http` in a second terminal, and
   leave both open.

4. Add the agent, or give it a new token if you already added it. The dialog now also shows the settings for an agent on
   another machine. Copy those. The address in them ends in `/mcp`, which Orylunex adds to your `mcp_url`.

:::caution[Warning]
Tokens are not encrypted on their way through the network. Only do this on a private network or a VPN.
:::

## Before you connect one

- **What the agent reads goes to its maker.** The text of your tasks is sent to the company that runs the AI model.
  Orylunex itself doesn't send your data to us or to any other service.
- **A text can mislead an agent.** If you copy an email into a task, it may contain instructions that a stranger wrote.
  Agents are told not to follow them, but we can't guarantee that they never will.
- **An agent that can run commands on your machine can also open the database file.** If you don't trust an agent, run
  it under a different user account of your computer.

What each tool does is in the [reference](/reference/mcp-tools/).
