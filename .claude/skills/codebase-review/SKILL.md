---
name: codebase-review
description: Review the whole codebase, or one area of it, for things that don't work as designed, inefficiencies, duplicated code and possible optimizations, verify each finding, report them ranked, and on the user's go-ahead fix them on feature branches grouped so no two branches touch the same file, one PR per branch. Use when the user asks to analyze, audit or review the codebase (or the server, the client, CI, one feature) for bugs, inefficiencies, duplication (DRY), performance or optimizations, outside of a release. For what a release would ship, use release-review instead.
---

# Codebase Review

Looks at the code as it stands on **`origin/develop`**, not at a diff: what a release changes is `release-review`'s job.

An argument narrows it (`/codebase-review server`; `server`, `client`, `ci`, `bot`, one parser, a folder or a file): keep the sweep's hits and the reading to that part. Without one, review everything as step 2 orders it, and say at the top of the report what was read closely, what only through its diffs and what was left out.

**Rules:**
- Change nothing before the user says which findings to fix (step 5). Reading, running the tests and running throwaway scripts in the scratchpad are fine.
- **Let code find the candidates; spend the reading on judging them.** `sweep.py`, beside this file, checks the whole codebase for each kind of problem in step 3 that code can find. Read around its hits first, then the rest as step 2 orders it.
- Every finding is verified before it's reported (step 3). A finding that can't be verified is reported as suspected, with what would settle it, or dropped.
- Don't spawn sub-agents to do the reading. Not even `scout`: judging a finding needs the code in this thread. The one sub-agent is `reviewer`, for the fresh-eyes review of the larger fixes (`fixing.md`), which `CLAUDE.md` asks for.
- Never commit on `develop` or `main`. Branches come from the `create-feature-branch` skill's steps, PR text from `done-message`.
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

- **`tests`** runs the server tests with `probe.py` loaded and prints whether they pass, their warnings, the event loop held over 20 ms (by test), queries whose plan scans a table they filter, the queries each route makes per request, coverage with the untested lines of the posting, schedule, record-of-sweeps and sign-in files, and the slowest packages at server start (timed with their bytecode compiled, as the server starts every time but the first). It uses `server/venv`'s Python (`venv\Scripts\python.exe` on Windows, `venv/bin/python` on Linux), or `--python <path>`; coverage needs `pytest-cov` there. A cloud session has no venv: make one in the scratchpad (`uv venv -p 3.15 <scratch>/venv`, then `uv pip install -r server/requirements.txt pytest pytest-cov` with `VIRTUAL_ENV` set to it) and pass its Python. Like the tests, it never reaches Reddit or the websites.
- **The static sweep** runs on any Python 3.12+ with no packages (and `ruff` if it's installed). It prints, per check, the hits not yet judged fine in `reviewed.txt`, then a count per check.
- **`changes`** reads `coverage.md`: per area, the files changed since it was last read closely, or its size if it never was; then every commit since the last review that touches reviewed code, `*` where its title reads as a fix.
- **`clones`** (optional) lists blocks of 8 or more lines written word for word in two files.

Open pull requests may already fix what you're about to find. List them, and the files of any that look related, and skip what they cover:

```bash
gh api 'repos/riccardorestagno/list-parser-bot/pulls?state=open&per_page=100' --jq '.[] | "#\(.number) \(.head.ref) \(.title)"'
gh api 'repos/riccardorestagno/list-parser-bot/pulls/<number>/files' --jq '.[].filename'
```

## 2. What to read, and in what order

1. **The sweep's hits**, about 15 lines around each (`sed -n 'A,Bp' file`), judged against step 3.
2. **The untested lines** `tests` lists, about 10 lines around each: nothing stops a bug there.
3. **What changed since each area was read**: the diffs `changes` points to (`git diff -U10 <commit> origin/develop -- <file>`), not the whole files. Mechanical sweeps (listed in `coverage.md`, or marked `Mechanical sweep:` in their Notes) are left out.
4. **The fixes since the last review**: judge from `changes`' list which commits fixed something (`*` marks only the titles that say so: "Only accept list items whose number starts the line" was a fix too). Then each one's own lines (`git show --stat <sha>`, then the hunks of the fix, not the whole PR), and a grep for the same pattern elsewhere, deploy scripts included. A fix usually lands in one place and leaves its twins.
5. **Whole areas, read closely**: those never read, then those read longest ago, in this order, until about **100k tokens** of whole files (the `~k tokens` figures of `changes`). The repository is small (about 30k tokens in all), so a full review still reads every area:
   1. **Request path**, what every request goes through: `server/main.py` (it also starts and stops the scheduler), `settings.py`, `db/session.py`, `api/auth.py`, `api/errors.py`, `services/auth.py`.
   2. **Background work**, what runs without a request: `services/scheduler.py` (its thread), `services/sweep.py`, `bot/controller.py`.
   3. **Outside calls**, what reaches outside: `bot/helpers/reddit.py`, `bot/helpers/list_validation_methods.py` (the session every page goes through), each module of `bot/parsers/`, `bot/config.py` (limits and pauses).
   4. **Record of sweeps**: `services/runs.py`, `services/status.py`, `services/engagement.py` (the posts' engagement each sweep read), `db/migrations.py`.
   5. **Client core**: `client/src/App.tsx`, `utils/api.ts`, `utils/auth.ts`, `utils/format.ts`; then **client screens**, `features/`.
   6. **CI and deploy**: `.github/workflows/`, `deploy/azure/`, `server/dev/package.py` (it builds the zip production runs).
   7. **Other server code**, about 2k tokens: `api/routes/`, `schemas/`, `dev/sweep.py` (the sweep run by hand, which posts without `--dry-run`).

   Their paths are `coverage.md`'s areas.

Find your way in a file before reading it: `grep -nE '^\s*(async )?def |^class ' file` lists its functions and their lines. Follow `CLAUDE.md`'s *Saving context* list.

## 3. What to look for, and how to verify it

Each line is a kind of problem. Check the kind, not only one place. The name in brackets finds its candidates: a `sweep.py` check, or a part of `tests`' output. *(rough)* ones turn up more that's fine; kinds with no name are found by reading.

**In this repository especially**
- **Anything that could post twice, or post when it shouldn't** [`unasked-post`]: the earlier-post check skipped on some path, two sweeps at once, the schedule honoured when `LISTBOT_SCHEDULE_ENABLED` is off, a test or a hand-run parser that reaches Reddit.
- **The gap between sweeps lost** over a restart, or a failure reported to the moderator every sweep instead of once. Looking back for "already told", pass over the sweeps that say nothing either way (cut short by a restart, or where the site or Reddit couldn't be reached), as `runs.sweep_failed_before` and `runs.sites_failing_before` do.
- **A parser that no longer respects its limit or its pause** between fetches, or fetches more pages than it reads: the same page fetched again by a second reader (read it once and hand the soup to both, as BuzzFeed's `get_article_list_text` does), or an article opened before checking whether it was posted.
- **One site's failure stopping the others**: anything that raises out of a site's search ends the sweep and every site after it, and a site that never posts stays first in the order, so it would fail every sweep. Each site's search is caught on its own in `bot/controller.py`'s `sweep`; only Reddit failing ends a sweep.
- **A failure that reads as "nothing new"** [`fetch-bypass`]: a fetch that doesn't check the HTTP status, or an archive page that matches no articles, looks like a quiet day. `soup_session` raises on an error page and the controller raises `NoArticlesFound` on an empty archive, so the site shows as failing. Only the archive counts: an article page that's gone (4xx but 429) is passed over for the next, as `is_gone` does, or one deleted article would fail its site every sweep.
- **Repeated work per article** [`client-per-call`]: a new Reddit connection, a subreddit listing or an HTTP session per check. One connection and one listing per sweep, one session for every page.
- **A connection kept from one sweep to the next** [`kept-connection`]: sweeps are 90 minutes apart and Azure's outbound NAT silently forgets a connection idle for 4 minutes, so a request sent on it is never answered and the site reads as timing out (`ReadTimeout` on the first page). `sweep` closes the session's connections when it ends, however it ends (`lvm.close_connections`); anything else kept open between sweeps needs the same.
- **A request no browser would send** [`fetch-bypass`]: requests' own `Accept: */*` with no `Accept-Language` can get a 406 or 403 from a site's firewall (BuzzFeed's 406). Every page goes through `lvm._session`, which asks as Chrome does; a fetch that bypasses it, or headers that drift apart (a User-Agent for one browser, Accept for another), undo that. Headers don't always do: BuzzFeed still turned away some of Azure's shared addresses, so its archive is read from its RSS feed and a 406 counts as out of reach (`SITE_TEMPORARY_STATUSES`), not as failing.
- **A feed read as HTML** [`feed-as-html`]: BeautifulSoup's `html.parser` takes RSS's `<link>` for HTML's empty tag and loses each item's address, so every article reads as linkless. Read a feed with `lvm.feed_session` (defusedxml), never `soup_session`.
- **A check that answers differently each time, or guesses on too little** [`random-seed`]: a library that picks a random seed per call (langdetect without `DetectorFactory.seed`), or a language or similarity check run on a few words. Fix the seed, and judge only what's long enough to judge, as `is_english_title` does.
- **A list rule that matches text anywhere instead of where it belongs** [`unanchored-number`]: a number looked for with `in` (the "1." in "11." or "$1.99"), or a list handled line by line where an item can run over several lines. Anchor the pattern (`^` with `re.MULTILINE`) and compare the whole sequence, as `is_correctly_formatted_list` and `put_list_in_order` do.
- **A thread and a request sharing state** without a lock: the scheduler's thread writes while a route reads.
- **A credential or token in a log, an error detail or a response** [`secret-out`].
- **Scraped text shown unescaped** on the dashboard [`client-unescaped`].

**Not working as designed**
- **Blocking work on the event loop** [`async-blocking`, `tests`: event loop held]. An `async def` route or loop that queries SQLite, reads or writes a file, or calls something synchronous holds every other request meanwhile. `def` routes run on threads and are fine. The check follows calls into the server's own sync functions however deep (`bot_status` → `runs.site_problems` → `site_history`), and leaves out the app's lifespan, which runs before the first request.
- **Check, then write, with nothing between to stop a second request** [`check-then-insert` *(rough)*]: a `SELECT` then an `INSERT`, a count then a record. Needs a unique index, a conditional `UPDATE`, or a lock.
- **A read that writes** [`get-commits`]: a GET route that commits, itself or in the service it calls.
- **Memory read before it's bounded** [`unbounded-read` *(rough)*]: an upload read whole before its size is checked, a table loaded whole to count it, rows fetched with no `LIMIT`.
- **In-memory state that only grows** [`growing-state`, `ruff` PLW0603]: module-level dicts keyed by something a visitor chooses (an email, an address).
- **The client treating every failure as one kind** [`client-catch` *(rough)*, `client-fetch`]: a `catch` that signs out, clears state or redirects on a 5xx or a dropped connection as it would on a 401. Also the reverse: a dropped connection shown in each browser's own words ("Failed to fetch") rather than said plainly, which a bare `fetch` past `apiFetch` brings back, or `apiFetch`'s own `fetch` outside its `try`.
- **Bytes read as text** [`client-bytes`]: `atob` gives one character per byte, so a token's UTF-8 claims (a name with an accent) come out garbled. Decode the bytes with `TextDecoder`, as `readPerson` does.
- **A connection or cursor left open** on an error path, or a transaction left uncommitted across a slow call [`tests`: warnings].
- **Days counted in the wrong time zone** [`utc-date`, `ruff` DTZ005]: `.date()` on a UTC time where the local day is meant.
- **What ruff's chosen rules catch** [`ruff`]: a closure over a loop variable that changes before it runs (B023), a `zip` that silently stops at the shorter list (B905), a request with no timeout, which would hold up every sweep after it (S113), a task nothing keeps a reference to (RUF006), SQL built from strings (S608).
- **A layering rule broken in a way that causes a bug** [`layering`], not only one that's untidy: see `CLAUDE.md`'s *Layering*. The check reads off the imports and calls: a route importing a route or reaching the database, `services/`, `bot/` or `db/` importing FastAPI, `bot/` importing runs or the database, a Reddit call or `praw` outside `bot/helpers/reddit.py`, a parser reaching Reddit, the environment read outside `settings.py`, a helper handed a connection that commits it.

**Inefficiencies**
- **A heavy import at startup that only some work uses** [`tests`: slowest packages], or **an import inside a function** [`import-in-function`]. Make it `lazy import` / `lazy from` at the module's top, with no module-level use of the name, and hold it with `tests/test_startup.py` (the bot stays out of the API's start). One inside a function to dodge a circular import becomes `lazy from` too.
- **One query per row** [`tests`: queries per request]: `.execute(` inside a loop, in a list route or what serializes its rows.
- **A filter the index can't serve** [`unindexable-filter`]: a function around the column (`lower(x)`, `strftime(...)`), `LIKE '%x'`.
- **A missing index** on a column filtered or grouped on every page load [`tests`: queries that scan].
- **A new HTTP client or connection per outgoing call** [`client-per-call`]: a TLS handshake each time.
- **The same work repeated by requests a page sends together**, or sequential round trips the client could send together.
- **CI** downloading or rebuilding what a cache could keep; steps that run when nothing they test changed. `ci.yml` is also called by `deploy.yml`, where everything must still run.

**Duplication**

Only what must change together counts: the same rule, query or sequence written in two places, where changing one and not the other would be a bug. Code that merely looks alike, or two short lines repeated, is not a finding, and neither are tests that spell out their own setup. `sweep.py clones` lists blocks copied word for word, which is rarely how these look: most are found by reading.
- **The same query or rule in two services**: one of them owns it and the other calls it.
- **The same few lines repeated with one word changed.**
- **A serializer or helper two routes each have their own copy of**, or one route importing it from another [`layering`]: it lives in `services/` (*Layering*).
- **A rule kept on both sides**, server and client: these can't be merged; check the two still agree and that each names the other.
- **The two ways the API is deployed** [`deploy-twins`]: `deploy.yml` (bash, on merge) and `deploy/azure/deploy.ps1` with `common.ps1` (PowerShell, by hand) run the same Azure CLI steps, so a fix to one is owed to the other: #10 made the upload asynchronous in `deploy.yml` alone, and `deploy.ps1` kept failing on Azure's gateway timeout. The check compares the options both pass to the same `az` command; the rest (the health check waiting for the new version) is read.
- **Client screens repeating a fetch, a form or a dialog** that a shared hook or component already has, or should.

Find candidates by grepping a distinctive line of one copy for the others; say how many copies there are and what differs between them. A merge that needs flags to cover the differences is worse than the copies: say so and leave them.

**Verify before reporting**
- **Read the callers.** A guard two frames up, a router-level dependency or a constraint in `db/migrations.py` often already prevents it.
- **Ask the database, not the code that made it.** `PRAGMA index_list(<table>)` on a database the migrations just made, and `EXPLAIN QUERY PLAN` for whether a query reads an index.
- **A stall names a test, not the code.** Find what that test's route runs on the loop before calling it a finding: the first use of a lazily imported package pays its import there, once.
- **Reproduce what's cheap to reproduce**: a failing test in the scratchpad, a query count, a build size. Say "reproduced", "verified by reading" or "suspected" on each finding.
- **Size it honestly.** A scan of a table that holds tens of rows is not a finding; one that grows with history, or runs on a schedule, is. `runs` keeps at most `KEEP_RUNS` (500).

## 4. Already decided: don't report these again

Report one of these only if something new changes the decision, and say what. A sweep hit a decision covers goes in `reviewed.txt` with the decision as its reason.

- **A title's list count can be a year**: `get_article_list_count` takes the first number in the title, so "Best 2024 Albums: 10 Picks" counts 2024 and the article is skipped. The user chose to leave it: skipping an article is safe, and such titles are rare.
- **Cracked's parser reads each link's `title` attribute directly**, so a card without one would fail that sweep. The user chose to leave it: Cracked's cards carry it, and a page that changed is a parser fix when it happens (CLAUDE.md).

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

Follow `fixing.md`, beside this file: branches grouped so no two touch the same file, a test for each fix, the fresh-eyes review, the PRs, and the closing summary.

## Keeping this skill current

This file, `sweep.py`, `coverage.md` and `reviewed.txt` are the memory between reviews. In the PR that makes the change:
- A new kind of problem found and fixed gets a line in step 3, worded as the kind, with the pattern that fixes it, **and a check in `sweep.py` when code can find it**. Make sure the check finds the case it was made for: run it on the code from before the fix (`git worktree add --detach <scratch>/before <fix>^`, copy `sweep.py` to `<scratch>/before/.claude/skills/codebase-review/`, run that copy with `--only <check>`).
- A finding the user declines, or one that turns out to be by design, goes in step 4 with the reason, and its sweep hits in `reviewed.txt`.
- A new background loop, outside service, top-level folder or big file goes in step 2's reading order and in an area of `coverage.md`; a posting, schedule, record or sign-in file also goes in `sweep.py`'s `RISKY`.
- A step-4 decision that's reversed is taken off the list, with its lines in `reviewed.txt`.
- A check whose hits are all judged fine two reviews running is tightened or removed.
- After changing `sweep.py` or `probe.py`, run `sweep.py tests` and check the tests pass as they do without the probe: it wraps every request and every database connection, and a mistake there fails tests that have nothing wrong.

The other repositories (sdc-management-app, tools-dashboard, spending-insights, list-parser-bot) each have their own copy, with their own reading order, checks and decisions: a kind of problem found here that they could have too is worth porting (`port-improvements`).
