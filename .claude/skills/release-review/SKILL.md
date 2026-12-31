---
name: release-review
description: Review what a release would ship (origin/develop against origin/main) for critical bugs, security holes and data risks, verify each finding, ask which to fix, and fix those on a branch off develop. Reads the diff with a second, independent reader, rehearses the upgrade on a made-up record of sweeps and runs the tests the changes reach. Use when the user asks to review a release, check develop before it goes to main, or look for what could go wrong in production with what's about to ship. For the code as it stands, outside a release, use codebase-review instead.
---

# Release Review

Reviews **`origin/develop`** against **`origin/main`** for what could go wrong in production: posting to Reddit, sign-in and secrets, data and migrations, outside services and background work.

**Rules:**
- Never change `develop` or `main`, never push, and never open a PR unless asked. The one thing a review writes to GitHub by itself is the status that says it was done (step 5). Fixes go on a new branch off `origin/develop` (step 6).
- Change no code before the user chooses what to fix (step 5).
- Every finding is checked against a concrete path to failure before it's reported (step 4).
- Nothing here reaches Reddit or the websites: no sweep is run by hand (`dev.sweep` signs in to Reddit even with `--dry-run`), and no server is started with `LISTBOT_SCHEDULE_ENABLED=true`.
- The repository is public, its commit statuses included: a security hole is described only in the report to the user.

**Values found in one command are written out in the next.** Each command runs in a new shell, so a variable set earlier is empty later, and a command given an empty one quietly shows something else. Below, `<main>`, `<develop>`, `<worktree>` and `<python>` stand for the values step 1 gives: type them in.

---

## 1. Pin what is being reviewed

```bash
git fetch origin main develop
git rev-parse --short origin/main        # <main>
git rev-parse --short origin/develop     # <develop>
git log --oneline origin/main..origin/develop
git log --oneline --no-merges origin/develop..origin/main
git diff --stat origin/main...origin/develop
git diff --shortstat origin/main...origin/develop -- server client/src devvit/src deploy .github ':!server/tests' ':!*.test.ts' ':!*.test.tsx'     # its size, for step 2
```

- **Nothing to release:** stop if `origin/main..origin/develop` is empty.
- **A hotfix on main:** if the `--no-merges` log of `origin/develop..origin/main` isn't empty, say so at the top of the report. Without `--no-merges` it always lists the merge commits of past releases, which aren't hotfixes.

Review a throwaway worktree, so the user's working tree isn't touched. Put it in your scratchpad:

```bash
git worktree add --detach <scratchpad>/release-review-<develop> origin/develop     # <worktree>
```

Remove it when the review ends, however it ends: `git worktree remove --force <worktree>`.

**`<python>`** is a Python 3.15 with the packages `develop` would ship. Most releases here bring package updates, and the main clone's `server/venv` may have older packages, or be an older Python that fails on the first `lazy import`. So make one for the review, in the scratchpad:

```bash
py -3.15 -m venv <scratchpad>/venv     # Windows; python3.15 on Linux; in a cloud session, as CLAUDE.md's Python rules say
<python> -m pip install -q -r <worktree>/server/requirements.txt pytest     # <scratchpad>/venv/Scripts/python.exe on Windows, venv/bin/python on Linux
<python> --version     # 3.15
```

---

## 2. Read the changes, twice

One reader misses things. So every release gets two readings that don't know of each other's findings.

### The second reader
Start it first, in the background: the `reviewer` subagent.
- **Up to about 3,000 added lines** (step 1's last command), as nearly every release here: one `reviewer`, for the whole release.
- **More:** one per area, side by side, 4 at most, split so that each has a similar amount to read and every changed file is in exactly one list. A feature's server and client code go to the same one, since bugs sit between them.

Give each, as it starts with no context:
- `<worktree>`, the range `origin/main...origin/develop`, its files, and a paragraph per feature of what it's meant to do (from the commit messages);
- the *What to check* list below, and the path of `<worktree>/.claude/skills/codebase-review/checklist.md`;
- what isn't a finding: that folder's `decided.md`;
- to say, at the end, which files it read closely, only skimmed, or left.

**Don't tell it what you suspect or have found:** it would look there too, and not elsewhere. Its findings are candidates like yours, and go through step 4.

### Your own reading
Group what changed into **posting**, **access and security**, **data and migrations**, **outside services and background work**, **deploys and contracts**.

1. Read `<worktree>/.claude/skills/codebase-review/checklist.md`: the kinds of bug this app has had. Look for each kind the changes could have brought back. Its `decided.md` lists what not to report again; name in one line what it marks *Left for later*.
2. Run the sweep, a few seconds, which finds many of those kinds by code, and judge its hits in changed files. A hit is a place to read, not a finding:
   ```bash
   <python> <worktree>/.claude/skills/codebase-review/sweep.py
   ```
3. Read the diff (`git diff origin/main...origin/develop -- <file>`). Read a whole file in the worktree only where the diff can't be judged alone: the sweep and scheduler, `bot/helpers/reddit.py`, `api/auth.py`, migrations.

Keep a list of the files read closely, skimmed and left, for the report. Lock files and tests can be left; code that touches posting, access or the record of sweeps can't.

### What to check
- **Posting:** Nothing posts twice (the earlier-post check, and article links kept exactly as they were), nothing posts when the schedule is off or in tests, one sweep at a time, the gap between sweeps kept after restarts, parsers still within their limits and pauses, failures reported to the moderator once rather than every sweep.
- **Access & Security:** Every router but `/` and `/health` behind `signed_in` (the dashboard's token, for this app's id), sign-in never turned off when deployed, Reddit credentials and tokens never logged or returned (a run's error details included), query injection, XSS from scraped titles shown on the dashboard.
- **Data & Migrations:** Safe execution of `db/migrations.py` on existing DBs, default values for existing rows, old runs pruned without losing the latest.
- **Outside services:** the tests answer with stand-ins, so nothing has checked what the real service accepts. For a call that's new or changed, or an update of a package that makes it (`praw`, `prawcore`, `requests`, `PyJWT`), check it against the current documentation or the package's changelog.
  - *Reddit:* what it refuses (a post or a message over its length limit, a flair, a rate limit, a password or app secret that no longer works), and what a refusal leaves behind: `post_to_reddit` submits, then sets the flair, so the second can fail once the post is up. A line dropped after Reddit took the post must not make the next sweep post it again.
  - *The websites:* an error page, a firewall that turns the server's address away now and then (BuzzFeed's 406), a request to slow down (429), a page that never answers. Each counts as out of reach or failing as `services/sweep.py` sorts them, and never as "nothing new".
- **Background work:** the schedule's thread (`services/scheduler.py`) and the sweep it runs. A sweep that a deploy cuts short, one that fails halfway or can't be recorded, two at once, a restart after days off: what's posted or told twice, or never, and whether the next sweep still comes.
- **Deploy & Contracts:** Schema matching between server and client (`client/src/utils/types.ts` / `api.ts`), the client calling `API_BASE_URL` and nothing at `/` (it is served under `VITE_BASE_PATH`), settings and workflows (`server/settings.py`, `.github/workflows/`).

---

## 3. Try it

Start these while the reading goes on: they don't depend on each other.

### Rehearse the upgrade, every time
```bash
<python> <worktree>/.claude/skills/release-review/rehearse_upgrade.py origin/main origin/develop --keep <scratchpad>/upgraded
```
Takes about half a minute. `main`'s code makes a small record of sweeps, `develop`'s starts on it twice, then the rows and the dashboard's answers are compared, and `develop` makes its first sweeps with stand-ins for Reddit and the websites: nothing posted before the release may be posted again. `--keep` leaves the upgraded data in a new folder, for the screens below.
- **FAIL** is a finding, unless the release means it: then say so in the report, and correct the script if it will mean it from now on.
- **LOOK** is a difference to explain from the diff. One you can't explain is a finding.
- It knows only what the made-up record has, and both sides run on `<python>`'s packages. For a migration step that changes existing rows, also ask which older or odd rows it could meet, and try one.
- When `main` can't make the record, a function or test helper the script calls has changed: say that nothing was rehearsed, and correct the script in the fix branch.

### Tests
CI ran the server's whole suite on each pull request that touched `server/`, but only the client tests its changes reach, and pull requests merged side by side were never tested together. The release's own pull request runs everything, but after this review. Here, run the tests of the changed modules (the whole server suite when `requirements.txt` changed), and all the client's with its build when the client changed:

```bash
cd <worktree>/server && <python> -m pytest -q tests/test_<resource>.py tests/test_<other>.py
cd <worktree>/client && yarn install --frozen-lockfile && yarn test --run && yarn build
```

Test modules are in `server/tests/`, named for the route or service they cover. A failing test or a build that breaks is a **Critical** finding.

### The changed screens, in a browser
When the client or an answer it reads changed, open the dashboard on the data the rehearsal kept. Both ports are its own, so a server the user has running isn't touched. Run each in the background (`yarn install --frozen-lockfile` first, if the tests didn't):

```bash
cd <worktree>/server && LISTBOT_ENV_FILE= LISTBOT_DATA_DIR=<scratchpad>/upgraded LISTBOT_SCHEDULE_ENABLED=false LISTBOT_AUTH_DISABLED=true LISTBOT_ALLOWED_ORIGINS=http://127.0.0.1:5275 <python> -m uvicorn main:app --host 127.0.0.1 --port 8102
cd <worktree>/client && VITE_API_URL=http://127.0.0.1:8102 yarn dev --host 127.0.0.1 --port 5275 --strictPort
```

Open `http://127.0.0.1:5275/`, in light and dark and at a phone's width: a failing site is marked, a sweep's details open, and the engagement section has its sites and posts. Read the console's errors. The bar with who is signed in shows only with a token; a made-up one will do here, set in the page's console before a reload: `localStorage.setItem('tools.token', 'x.' + btoa('{"email":"person@example.com","name":"Person"}') + '.x')`. Stop both servers when done.

**If a check can't run, say which and why. Don't call it passing.**

---

## 4. Verify and classify

Judge the second reader's candidates with your own. Try to disprove each one before it goes in the report: follow it from its entry point and see whether a guard or a caller already prevents it. Mark each one **Confirmed** (reproduced, or the path read end to end) or **Suspected** (with what would settle it). "Confirmed" covers the case as you describe it, not a wider one.

- **Critical:** Posting twice, posting when it shouldn't, an endpoint open without sign-in, a credential leaked, migration failure, broken build.
- **High:** Broken functionality on key user flows, export/import corruption, unhandled edge cases in core logic.
- **Medium:** an edge case few will meet, an unclear message, something noticeably slower.
- **Low:** cosmetic, or worth knowing but not worth holding the release.

Report all four. Critical and High get the full entry below; Medium and Low one line each.

---

## 5. Report, then ask

Write the report to `<scratchpad>/release-review-<develop>.md`, and paste the whole report into your reply as well. The file is only a copy. The user reads the report in chat, so a link to the file or a list of headlines is not enough:

```markdown
### Release review: `<main>` → `<develop>`

#### Findings
**F1 · Critical · Confirmed — <what goes wrong, in a few words>**
- **Where:** `server/services/<module>.py:142`
- **What goes wrong:** <who does what, and what they get instead of what they should>
- **Fix:** <the smallest change that fixes it>

**F2 · Medium · Suspected — <one line: where, and what goes wrong>**

#### Checked
- **Read closely:** <the areas or files> · **Skimmed:** <...> · **Not read:** <..., and why>
- **Upgrade rehearsal:** <passed, or what it showed>
- **Tests, build and screens:** <what ran, how it went, what was opened>
- **Not checked:** <what couldn't be, and what that leaves open>

#### To do by hand
- <What someone must do around this release that no code change covers: a setting or secret to add, a one-time step, a hotfix to merge back into develop first>
```

Say what wasn't read as plainly as what was: "nothing found" in files nobody opened isn't a result.

Before replying, record on GitHub that this commit was reviewed: a commit status, which `release-pr-message` reads from any clone or cloud session. It takes the full hash. Everyone can read it, so it says only that the review was done, never what or how much it found:

```bash
gh api repos/riccardorestagno/list-parser-bot/statuses/$(git rev-parse <develop>) -f state=success -f context=release-review -f description="Reviewed against <main>"
```

`success` means the review was done, whatever it found. If GitHub refuses it, say in the report that the review isn't recorded, and why.

End that same reply by asking which findings to fix (`F1`, `F2`, ...), as its last line, and wait for the answer. Don't ask with the AskUserQuestion tool. Its dialog covers the reply, so the user would see only the findings' titles and not the report. If the answer is none, remove the worktree and go to step 7.

---

## 6. Fix what was chosen

1. Check `origin/develop` is still at `<develop>` (`git fetch origin develop`). If it moved, say so and review what's new before fixing.
2. Create the branch with the `create-feature-branch` skill, named for what it fixes (`fix-<what>`).
3. Fix each chosen finding completely and nothing else, **one commit per finding**, each with a test that fails without it. Look for the same bug in the code's other callers and copies (the other parsers, `deploy.ps1` beside `deploy.yml`), and fix it there too. Leave out refactors and anything the finding doesn't need.
4. Run the tests of what was touched again.
5. Have a `reviewer` read the fixes (`git diff origin/develop..HEAD`), whatever they touch: a fix can be incomplete, or bring a bug of its own. Judge what it reports, and put each correction in its finding's commit.
6. Add what `CLAUDE.md` asks `codebase-review` to keep: a new kind of problem in its `checklist.md`, with a check in `sweep.py` when code can find it. Findings left unfixed go there too, as step 7 says.
7. Remove the worktree: `git worktree remove --force <worktree>`.

Don't push or open a PR unless asked.

---

## 7. Close

- The branch and its commits (`git log --oneline origin/develop..HEAD`).
- What was run and how it went.
- The findings left unfixed, and what must be done by hand.

**Findings left unfixed are written down**, or the next review finds them again and nobody remembers why they stayed. They go in `.claude/skills/codebase-review/decided.md`: one that's by design or declined with the reason, one put off as *Left for later*, with what reproduces it and a sketch of the fix. A security hole that's still open doesn't, since the repository is public: say to the user that it's written down nowhere else. They go in the fix branch. When nothing was fixed there's no branch: offer to make one for them, and make it only on a yes.
