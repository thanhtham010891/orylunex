---
title: Agent team
---

:::danger[Caution]
`orylunex orbit` is an experiment. It has been tried on one small Node project only, and may change in any version. It
runs AI agents for hours without anyone watching. They run **as your own user**, and only Claude Code's sandbox limits
what they can do. Try it first on a repository where losing work would not hurt you, and don't keep passwords or keys in
it. Windows is not supported.
:::

`orylunex orbit` is a command that runs a team of AI agents. They write the code of a project for you. You describe what
you want, approve the plan, and merge the result. If you only want one agent that helps with the plan, read [Connect an
agent](ai-agents.md) instead.

## How it goes

1. **You** describe what to build in the project's description, the Brief.
2. **The project manager**, an agent, plans the milestones and the tasks. The plan waits for your approval.
3. It adds other agents as its **teammates**. Each does one kind of work, such as writing code or reviewing it.
4. Every task gets its own Claude Code session and its own git branch. The project manager decides who reviews and tests
   the work.
5. The code of a finished task is merged into the branch of its milestone.
6. **You** look at each finished milestone, merge its branch yourself, and approve it. The team does not merge into your
   main branch.

If the Brief doesn't answer something, the agents [ask you](answers.md).

## What you need

- [Claude Code](https://code.claude.com/docs/en/setup) 2.1.314 or later, logged in with your subscription. The team
  works on that subscription and uses up its limits.
- `git` 2.38 or later, and the repository of the project on the same machine.
- Orylunex itself, running.
- The MCP server of Orylunex. The agents use it to reach Orylunex. The first step of [Start the
  team](#start-the-team) runs it.

## Write the Brief

The team only knows what you tell it in the Brief, so try to answer these questions:

- **What** should exist at the end, and for whom?
- **What is out of scope?**
- **Which language, framework and database** should it use?
- **How do you check it?** List the commands that must pass, such as `npm test`.
- **When** should it be ready?

Never write passwords or keys in it.

### Rules by tag

Different work needs different care. Code should be tried by someone who didn't write it, while a text for your customers
should wait for your yes. Write such rules in the Brief, one for each tag, and the team follows the rule of a task's tag.

1. Open the project's **Overview** and press **Edit** on its description.
2. Press **Add rules by tag**. This adds four examples at the end of your text.
3. Change them to fit your project, and delete the ones you don't need. Then press **Save**.

A rule is one line that starts with the tag:

```markdown
## Rules by tag

- `coding`: write the code with its tests. Someone who did not write it tries it before it goes to the PM.
```

The PM gives its tasks the tag that fits. You can tag a task yourself too.

- Give a task only one tag that has a rule.
- Write the tag on the task exactly as in the rule.
- A tag without a rule is only there to find tasks by.
- If you rename a tag in the rules, change it on the older tasks too.

To try the work, an agent has to be able to start it. The file `orbit.toml`, which you make in
[Start the team](#start-the-team), already has these two lines. Change them there. The first lists the commands the agents
may run, and the second lets them open a page on your machine:

```toml
allowed_tools = ["Bash(npm run *)"]
localhost = true
```

## Start the team

1. Run the MCP server in the background with `orylunex service install --mcp`. If you run Orylunex in a terminal
   instead, open a second one, run `orylunex mcp --transport http` there and leave it open.
2. In the project's **Settings**, under **Team**, press **Add PM** and give it a name.
3. More fields appear. Set **Teammates at once** and the models they may use, then press **Save limits**. The default is
   4 teammates. With more of them you reach the limits of your subscription sooner.
4. Press **Start orbit**. Fill in the folder of the repository, the **Base branch**, which is the branch you merge into,
   and the **MCP address** `http://127.0.0.1:8765`.
5. Press **Write orbit.toml**, then **Download**. Each time you write this file, the one before it stops working.
6. Move the file to its own folder outside the repository, and start the team from that folder. The example is for a
   project with the code `SHOP`. You find the code of yours in its **Settings**.

```bash
mkdir -p ~/.orylunex/orbit/SHOP
mv ~/Downloads/orbit.toml ~/.orylunex/orbit/SHOP/
cd ~/.orylunex/orbit/SHOP
chmod 600 orbit.toml
orylunex orbit
```

The file holds the token of the PM, and `chmod 600` keeps other users of the machine from reading it. Leave this
terminal open too while the team works.

At the first start, orbit checks the git folder of your repository, which takes a while when the repository is large. If
it finds something unusual, such as a link that another tool made, it shows you what it is. Type `yes` if you know it, and
the team starts. You are asked only once.

## While it runs

- Open **Waiting for you**. The first thing to come is the plan. To hear about the next ones while you do something
  else, [turn on notifications](answers.md#get-a-notification).
- See what everyone does on the project's page **Activity**.
- Look at the terminal from time to time, because some questions are asked only there. See the next part.
- Run `orylunex orbit --status` in the same folder to see what is done and what waits for you.
- Stop it with Ctrl-C. To let the team rest while the program runs, use **Pause agents** in the project's settings.

### Questions in the terminal

Some files decide what the agents and your machine do, so the team can't change them without you.
These are `CLAUDE.md`, `AGENTS.md`, the folder `.claude/`, the settings of packages, and the files you list as
`guarded`. When a task changes one of them, the terminal shows a question with a number. Type your answer there and
press Enter:

| Type     | To                                      |
| -------- | --------------------------------------- |
| `show 1` | See the change that question 1 is about |
| `yes 1`  | Allow it                                |
| `no 1`   | Refuse it                               |

The task waits until you answer.

## Take the result

When a milestone is finished, the PM proposes to close it, and says what nobody has tried yet. Its code is on a branch
named `orylunex/m-` and the number of the milestone. Try it out first. In your repository, this shows you the code of
milestone 12:

```bash
cd ~/code/shop
git switch --detach orylunex/m-12
```

When you are happy with it, go back to your base branch, here `main`, and merge:

```bash
git switch main
git merge --no-ff orylunex/m-12
```

Then approve the proposal. Don't squash or rebase the branch, because the team then can't see that you merged it.

## Limits and options

The comments in `orbit.toml` explain the keys you may add, such as `guarded` for files the team may not change without
you. All options of the command are in the [reference](/reference/commands/#orylunex-orbit).

The team also keeps some of your subscription free for you. It runs at most 3 Claude Code sessions at once besides the
PM. It starts no new work once 60 % of the 5-hour limit is used, and stops at 80 %, or at 85 % of the weekly limit. You
can change these numbers in `orbit.toml`.

If you used `orylunex orbit` in version 0.1.1 or earlier, you can't continue that run or use its `orbit.toml` in this
version. Follow the steps in the [changelog](/changelog/) before you upgrade.
