---
name: create-feature-branch
description: Create a new feature branch named feature/<short-description> based off the latest origin/develop (never main), deriving the description from the currently staged changes and carrying all uncommitted work (staged, unstaged, untracked) over to the new branch. The branch pushes to its own origin/feature/<desc>, never to develop. Use when the user asks to create/start a feature branch or move current work onto a new branch, AND whenever Claude itself needs a branch before changing code (e.g. work requested while on develop or main) — never create branches by hand with `git switch -c`/`git checkout -b`.
---

# Create Feature Branch

`new_branch.py`, beside this file, creates `feature/<short-description>` from the latest **`origin/develop`** and moves the current uncommitted work onto it. What's left to you is the name, and the questions it may raise.

**Feature branches always start from `develop`, never from `main`**, whatever is checked out. `main` is the release branch that deploys to Azure; work goes into `develop` first through pull requests.

## 1. Choose the name

If the user passes an argument (e.g. `/create-feature-branch polygon parser fix`), use it. Otherwise read the **staged** changes (`git diff --cached --stat`, then the most significant files), or the unstaged and untracked ones when nothing is staged. With no changes at all, as when the branch is made before the work starts, name it from the task at hand; ask the user only when there's no task to name it from.

2 to 5 words, lowercase and joined by hyphens, 40 characters at most, saying *what the change does*: `polygon-parser-fix`, `sweep-history-filters`, not `updates` or `changes`.

## 2. Run the script

```bash
python .claude/skills/create-feature-branch/new_branch.py <short-description> --repo "<repo>"
```

`<repo>` is the absolute path of the checkout the session works in: its working directory, or the worktree's path when the session is in one. A worktree sits inside the main checkout, so give the path rather than relying on where the shell is; the script refuses a folder that isn't a checkout's own.

It checks everything first, then stashes the work, creates the branch, sets its upstream to its own `origin/feature/<short-description>` (never `develop`), restores the work with its staged and unstaged split, and asks git where a plain `git push` would go. It never commits or pushes.

## 3. If it stops

**"Nothing was changed"** (exit code 1): the checkout is as it was.
- **The name is taken or not a valid one:** run it again with another (a distinguishing word, or `-2`).
- **The current branch has its own commits:** only uncommitted work moves. Ask the user whether the commits stay on that branch, and if so add `--leave-commits`.
- **The work conflicts with `develop`:** ask the user whether to go on and resolve it on the new branch, and if so add `--allow-conflicts`.
- **An untracked file is in `develop` too:** compare the two, and ask the user before deleting or moving theirs.

**The branch is created and conflicts are left** (exit code 3): resolve them with the user. The work is also safe in the stash commit it names. Until all of it is back, never drop that entry, and never run `git stash clear` or `git reset --hard`. Then drop that entry and no other: every worktree shares the stash.

**Anything else:** stop and report what it printed. Don't redo its steps by hand.

## 4. Report

In a few lines: the new branch and the commit it starts from, the branch the work came from, what came across, where a plain `git push` goes, and anything the script noted (an old local `develop`, staging that was lost). Don't commit or push unless the user asks.
