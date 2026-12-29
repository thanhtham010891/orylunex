---
title: Quick start
---

You need a computer with macOS or Linux, and a terminal. Windows has not been tried. By the end of this page, Orylunex
will be open in your browser.

## 1. Install

```bash
curl -LsSf https://github.com/thanhtham010891/orylunex/releases/latest/download/install.sh | sh
```

This adds the command `orylunex` for your user, without `sudo`. It uses [uv](https://docs.astral.sh/uv/), a tool that
installs Python programs. If you do not have uv, the script asks before it installs it.

Check that it worked:

```bash
orylunex --version
```

If the terminal answers "command not found", run `uv tool update-shell`, open a new terminal window and try again. If it
does not know `uv` either, use the full path that the last lines of the installer show.

## 2. Start

```bash
orylunex serve
```

Leave this terminal open, because closing it stops Orylunex. You can also stop it with Ctrl-C. Your data is safe in the
folder `~/.orylunex` either way.

## 3. Make your account

Open a **second** terminal and run:

```bash
orylunex account setup
```

It asks for your name and a password of at least 12 characters. The name is one word, such as `alice`. You only do this
once. You are now the **admin**, which means you can invite other people and change the settings.

## 4. Open it

Open <http://127.0.0.1:8764> in your browser and sign in with the name and password you just chose. This address only
works on the machine where Orylunex runs.

Before you add any work, open **Settings** at the bottom of the sidebar, go to **General** and set your **Working
days**. Until you do, Orylunex counts Saturday and Sunday as working days too. Set your **Time zone** on the same page,
so that tasks become overdue at midnight where you are. Then press **Save and confirm**.

## What next

- Make [your first plan](first-plan.md), step by step.
- Keep Orylunex running without a terminal: [run it in the background](maintenance.md#run-in-the-background).
- Work with others: [let other machines reach it](network.md), then [invite people](people.md#invite-someone).

## Look around with sample data

If you'd rather see Orylunex full of work first, you can make a second database with four example projects. Your own
data isn't touched. Stop `orylunex serve` before you start, because both use the same address.

```bash
orylunex --db sample/sample.db sample
orylunex --db sample/sample.db account setup
orylunex --db sample/sample.db serve
```

When you have seen enough, stop it with Ctrl-C and delete the folder `sample`.
