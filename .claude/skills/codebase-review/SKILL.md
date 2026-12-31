---
name: codebase-review
description: Review the whole codebase, or one area of it, for things that don't work as designed, inefficiencies, duplicated code and possible optimizations, verify each finding, report them ranked, and on the user's go-ahead fix them on feature branches grouped so no two branches touch the same file, one PR per branch. Use when the user asks to analyze, audit or review the codebase (or the server, the client, CI, one feature) for bugs, inefficiencies, duplication (DRY), performance or optimizations, outside of a release. For what a release would ship, use release-review instead.
---

# Codebase Review

Looks at the code as it stands on **`origin/develop`**, not at a diff: what a release changes is `release-review`'s job.

An argument narrows it (`/codebase-review server`; `server`, `client`, `ci`, `bot`, one parser, a folder or a file): keep the sweep's hits and the reading to that part. Without one, review everything as step 2 orders it, and say at the top of the report what was read closely, what only through its diffs and what was left out.

**Rules:**
- Change nothing before the user says which findings to fix (step 5). Reading, running the tests and running throwaway scripts in the scratchpad are fine.
- **Let code find the candidates; spend the reading on judging them.** `sweep.py`, beside this file, checks the whole codebase for each kind of problem in `checklist.md` that code can find. Read around its hits first, then the rest as step 2 orders it.
- Every finding is verified before it's reported (step 3). A finding that can't be verified is reported as suspected, with what would settle it, or dropped.
- Don't spawn sub-agents to do the reading. Not even `scout`: judging a finding needs the code in this thread. The one sub-agent is `reviewer`, for the fixes `CLAUDE.md` sends to it.
- Never commit on `develop` or `main`. Branches come from the `create-feature-branch` skill, PR text from `done-message`.
- Never run a sweep of the bot without `--dry-run`, never post to Reddit, and never fetch the live websites in a loop: tests stub them, and a review reads the code.

---

## 1. Start from a known state

```bash
git fetch origin develop
git log --oneline -1 origin/develop
git status --short
```

Review `origin/develop`. If the checked-out branch differs from it, say so and review a detached worktree of `origin/develop` in your scratchpad instead, running that worktree's `sweep.py`.

Then, from the repository root (PowerShell locally; the same commands work on Linux):

```bash
python .claude/skills/codebase-review/sweep.py tests     # a few seconds
python .claude/skills/codebase-review/sweep.py           # the static checks, a second
python .claude/skills/codebase-review/sweep.py changes   # what changed in each area since it was last read
```

- **`tests`** runs the server tests with `probe.py` loaded and prints whether they pass, their warnings, the event loop held over 20 ms (by test), queries whose plan scans a table they filter, the queries each route makes per request, coverage with the untested lines of the posting, schedule, record-of-sweeps and sign-in files, and the slowest packages at server start (timed with their bytecode compiled, as the server starts every time but the first). It uses `server/venv`'s Python (`venv\Scripts\python.exe` on Windows, `venv/bin/python` on Linux), or `--python <path>`; coverage needs `pytest-cov` there. A cloud session has no venv: make one in the scratchpad (`uvx uv@latest venv -p 3.15 <scratch>/venv`, then `uv pip install -r server/requirements.txt pytest pytest-cov` with `VIRTUAL_ENV` set to it) and pass its Python. Like the tests, it never reaches Reddit or the websites.
- **The static sweep** runs on any Python 3.12+ with no packages (and `ruff` if it's installed). It prints, per check, the hits not yet judged fine in `reviewed.txt`, then a count per check.
- **`changes`** reads `coverage.md`: per area, the files changed since it was last read closely, or its size if it never was; then every commit since the last review that touches reviewed code, `*` where its title reads as a fix.
- **`clones`** (optional) lists blocks of 8 or more lines written word for word in two files.

Open pull requests may already fix what you're about to find. List them, and the files of any that look related, and skip what they cover:

```bash
gh api 'repos/riccardorestagno/list-parser-bot/pulls?state=open&per_page=100' --jq '.[] | "#\(.number) \(.head.ref) \(.title)"'
gh api 'repos/riccardorestagno/list-parser-bot/pulls/<number>/files' --jq '.[].filename'
```

## 2. What to read, and in what order

1. **The sweep's hits**, about 15 lines around each (`sed -n 'A,Bp' file`), judged against `checklist.md`.
2. **The untested lines** `tests` lists, about 10 lines around each: nothing stops a bug there.
3. **What changed since each area was read**: the diffs `changes` points to (`git diff -U10 <commit> origin/develop -- <file>`), not the whole files. Mechanical sweeps (listed in `coverage.md`, or marked `Mechanical sweep:` in their Notes) are left out.
4. **The fixes since the last review**: judge from `changes`' list which commits fixed something (`*` marks only the titles that say so: "Only accept list items whose number starts the line" was a fix too). Then each one's own lines (`git show --stat <sha>`, then the hunks of the fix, not the whole PR), and a grep for the same pattern elsewhere, deploy scripts included. A fix usually lands in one place and leaves its twins.
5. **Whole areas, read closely**: all of them, in this order. The code reviewed is about 40k tokens in all, so a full review has no reading budget to spread. If it ever outgrows **200k tokens** of whole files (the `~k tokens` figures of `changes`), read up to that: the areas never read first, then those read longest ago.
   1. **Request path**, what every request goes through: `server/main.py` (it also starts and stops the scheduler), `settings.py`, `db/session.py`, `api/auth.py`, `api/errors.py`, `services/auth.py`.
   2. **Background work**, what runs without a request: `services/scheduler.py` (its thread), `services/sweep.py`, `bot/controller.py`, `bot/helpers/engagement.py` (the order the sites are searched in).
   3. **Outside calls**, what reaches outside: `bot/helpers/reddit.py`, `bot/helpers/devvit.py` (the calls to the app on Reddit), `bot/helpers/list_validation_methods.py` (the session every page goes through), each module of `bot/parsers/`, `bot/config.py` (limits and pauses).
   4. **Record of sweeps**: `services/runs.py`, `services/status.py`, `services/engagement.py` (the posts' engagement each sweep read), `services/insights.py` (the subreddit day by day), `db/migrations.py`.
   5. **Client core**: `client/src/App.tsx`, `utils/api.ts`, `utils/auth.ts`, `utils/format.ts`; then **client screens**, `features/`.
   6. **CI and deploy**: `.github/workflows/`, `deploy/azure/`, `server/dev/package.py` (it builds the zip production runs).
   7. **Devvit app**, what runs on Reddit and posts there: `devvit/src/server/posts.ts`, `insights.ts`, `app.ts`, `devvit.json`.
   8. **Other server code**, about 2k tokens: `api/routes/`, `schemas/`, `dev/sweep.py` (the sweep run by hand, which posts without `--dry-run`), `dev/insights.py` (only reads).

   Their paths are `coverage.md`'s areas.

Find your way in a file before reading it: `grep -nE '^\s*(async )?def |^class ' file` lists its functions and their lines. Follow `CLAUDE.md`'s *Saving context* list.

## 3. What to look for, and how to verify it

`checklist.md`, beside this file, lists the kinds of problem to look for, with the sweep check that finds each one's candidates. Read it before judging the first hit, or only the parts a narrowed review needs.

Verify each finding before reporting it:
- **Read the callers.** A guard two frames up, a router-level dependency or a constraint in `db/migrations.py` often already prevents it.
- **Ask the database, not the code that made it.** `PRAGMA index_list(<table>)` on a database the migrations just made, and `EXPLAIN QUERY PLAN` for whether a query reads an index.
- **A stall names a test, not the code.** Find what that test's route runs on the loop before calling it a finding: the first use of a lazily imported package pays its import there, once.
- **Reproduce what's cheap to reproduce**: a failing test in the scratchpad, a query count, a build size. Say "reproduced", "verified by reading" or "suspected" on each finding.
- **Size it honestly.** A scan of a table that holds tens of rows is not a finding; one that grows with history, or runs on a schedule, is. `runs` keeps at most `KEEP_RUNS` (500).

## 4. Leave out what's already decided

Read `decided.md`, beside this file: choices the owner made and findings that turned out to be by design. Report one only if something new changes the decision, and say what.

## 5. Report, then ask

Lead with whether the tests pass, the coverage, and what was read: per area of `coverage.md`, closely in full, through its diffs, or not at all. Then findings, most serious first, in three groups (**Not working as designed**, **Optimizations**, **Duplication**), each one a short paragraph:

```markdown
N. **<What goes wrong, in plain words>.** <Where: `path/file.py:line`>. <The path to failure, or what it costs>. <Reproduced | verified by reading | suspected>.
```

Then one line of the sweep: per check with hits, how many there were, how many were new to judge, and how many became findings.

End with which few to start with and why. Keep it to what the reader would act on: no list of everything checked and found fine.

Then stop and let the user choose. "Fix all" includes only what can be fixed safely as a change of its own: name what's left out and why, rather than half-doing it.

## 6. Record what was read

Whether or not anything gets fixed, so the next review starts where this one stopped:
- In `coverage.md`, set *Read closely at* and *On* to the `origin/develop` commit reviewed for each area read closely, in full or through all of its diffs, and *Last review* to the same commit. An area only skimmed keeps its old commit.
- In `reviewed.txt`, add each hit judged fine (`path check scope@hash` as the sweep printed it, then a few words of why), and delete the lines the sweep reports as matching nothing.

These go in the first fix branch; with nothing to fix, in a PR of their own (`feature/codebase-review-<date>`).

## 7. Fix what was chosen

Follow `fixing.md`, beside this file: branches grouped so no two touch the same file, a test for each fix, the PRs, and the closing summary.

## Keeping this skill current

`checklist.md`, `decided.md`, `sweep.py`, `coverage.md` and `reviewed.txt` are the memory between reviews. This file is only the steps: keep it under 15 KB, since a long session that's compacted keeps only the first 5,000 tokens of a skill. In the PR that makes the change:
- A new kind of problem found and fixed gets a line in `checklist.md`, worded as the kind in a sentence or two, with the pattern that fixes it (what happened that time goes in the code's docstring or its test; a kind already listed is reworded to cover it, not listed twice), **and a check in `sweep.py` when code can find it**. Make sure the check finds the case it was made for: run it on the code from before the fix (`git worktree add --detach <scratch>/before <fix>^`, copy `sweep.py` to `<scratch>/before/.claude/skills/codebase-review/`, run that copy with `--only <check>`).
- A finding the user declines, or one that turns out to be by design, goes in `decided.md` with the reason, and its sweep hits in `reviewed.txt`.
- A new background loop, outside service, top-level folder or big file goes in step 2's reading order and in an area of `coverage.md`; a posting, schedule, record or sign-in file also goes in `sweep.py`'s `RISKY`.
- A decision that's reversed is taken off `decided.md`, with its lines in `reviewed.txt`.
- A check whose hits are all judged fine two reviews running is tightened or removed.
- After changing `sweep.py` or `probe.py`, run `sweep.py tests` and check the tests pass as they do without the probe: it wraps every request and every database connection, and a mistake there fails tests that have nothing wrong.

The sibling repositories each have their own copy, with their own reading order, checks and decisions: a kind of problem found here that they could have too is worth porting (`port-improvements`).
