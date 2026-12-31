# List Parser Bot

A Reddit bot that posts list articles to r/buzzfeedbot, and a dashboard of what it did. A FastAPI server sweeps a few websites on a schedule for list articles (a number in the title) and posts the first one it hasn't posted before as a text post with every list item; it records each sweep in SQLite. A React client shows the sweeps and the bot's status. Deployed at riccardorestagno.com/tools/list-parser-bot, behind the sign-in of the tools dashboard (riccardorestagno/tools-dashboard), which owns the site and deploys this app's build; its `docs/apps.md` is the contract.

## Map

```
server/                  FastAPI + SQLite (sqlite3)
  main.py                app, CORS, router registration, the scheduler's start and stop, /health
  settings.py            every environment variable, read once; loads server/.env
  api/routes/            one module per resource (runs, status, engagement, insights); keep them thin
  api/errors.py          turns a service's AppError into the JSON an HTTPException gives
  api/auth.py            the dependency every router but /health has: the dashboard's token
  services/              business rules called by the routes (runs, sweep, scheduler, status, engagement, insights, auth)
  bot/                   the bot itself: the controller, one parser per website, Reddit and list helpers
  schemas/               request and response models, enums
  db/session.py          the connection every caller uses
  db/migrations.py       runs on startup: creates missing tables and columns
  dev/                   scripts a developer runs (sweep.py: one sweep by hand; insights.py: what Reddit says of the subreddit)
  tests/                 pytest; shared fixtures in conftest.py and support.py
client/src/              React 19 + TypeScript + Vite + Tailwind
  App.tsx                providers and the screen
  features/<feature>/    one folder per area of the screen
  utils/api.ts, types.ts the API helpers (apiFetch sends the token) and shared types
  utils/auth.ts          the dashboard's token in the browser, sending people to sign in
  utils/format.ts        times, durations and lists in words
devvit/                  the app that runs on Reddit (TypeScript, Devvit) and will take PRAW's place
  devvit.json            its name, permissions and the endpoints the server calls
  src/server/app.ts      the endpoints: check what's sent, answer; posts.ts posts, insights.ts counts
docs/devvit-port.md      the plan of that move: what's done, what's left, what Reddit must allow
deploy/azure/            Azure setup scripts (the API; the site is the dashboard's)
```

## Commands

```bash
cd server && python main.py            # API on :8002, docs at /docs (venv + pip install -r requirements.txt first)
cd server && python -m pytest -q       # server tests (needs pytest)
cd server && python -m dev.sweep       # one sweep by hand (posts; --dry-run only looks)
cd server && python -m dev.insights    # the subreddit's insights as Reddit gives them now (only reads)
cd client && yarn dev                  # web app on :5175, /api proxied to :8002
cd client && yarn test --run           # client tests (vitest)
cd client && yarn build                # type-check + build; CI runs this
cd devvit && yarn test --run           # the Devvit app's tests (vitest, Reddit's own test harness)
cd devvit && yarn build                # type-check + build into dist/
```

## Conventions

- **Nothing posts to Reddit unless asked to**: the schedule is off unless `LISTBOT_SCHEDULE_ENABLED=true`, a dry run (`python -m dev.sweep --dry-run`, one site with `--site`) or a test finds without posting, and tests never reach Reddit or the live websites (they stub them).
- **One way to Reddit at a time**: `LISTBOT_REDDIT_THROUGH` picks PRAW (the default) or the Devvit app for reading the subreddit and posting, and a failure of one never falls back on the other. The app must never post an article twice, whatever is retried: keep its claim before posting and its look at the subreddit's posts (`devvit/src/server/posts.ts`). Only the owner runs `devvit upload`, `playtest` or `publish`.
- **Be gentle with the websites**: keep the pause before each article fetched (`bot/controller.py`), each parser's limit on articles searched, and the check against the subreddit's recent posts before an article is opened.
- A new website gets its `ArticleType`, its settings in `bot/config.py` (active, archive link, limits), its module in `bot/parsers/` (`find_articles()` reads the archive, `get_article_list_text(link, count)` one article's list), and its place in the controller's `PARSERS`. A parser change keeps its article links exactly as they were: earlier posts' links are how the bot tells an article was posted before. The type's name is the post's flair, and the controller orders parsers by the flairs of the latest posts, so renaming one changes both.
- Websites change their HTML: a parser fix stays within that parser, and says which website changed what.
- Schema changes: add the column in `db/migrations.py` (`CREATE TABLE` for new databases, an `ALTER` in `run_migrations` for existing ones), with a default (or NULL) that suits the rows already there.
- Each resource has a test module in `server/tests/`; add or extend one with the change.
- Never log or return a Reddit credential or a token.
- In the client, import across folders with `@/` (`@/utils/types`) and within a folder with `./`.
- The client calls `API_BASE_URL` (`utils/constants.ts`) through `apiFetch` (`utils/api.ts`), never a bare `fetch` or a hard-coded host, and links nothing to `/`: the app is served under `VITE_BASE_PATH`. The dashboard's pages are `LOGIN_URL` and `DASHBOARD_URL`.
- A new router is included in `main.py` with `dependencies=signed_in`: only `/` and `/health` answer without a sign-in.
- Match the surrounding style: short docstrings and comments that say why, in plain words.
- Python 3.15. Defer an import with `lazy import` / `lazy from` (PEP 810) at the module's top, never an import inside a function (a circular import too); nothing at module level may use the name (constants, class bodies, decorators, default arguments), or it loads at once. The bot stays out of the API's start (`services/sweep.py`, held by `tests/test_startup.py`).
- **Run the server and its tests with the venv's Python and check `python --version` first**: an older one than 3.15 fails on the first `lazy import` with a `SyntaxError`, which means the venv was made with another Python and needs making again, not a code fix. A cloud session has no venv: make one with `uvx uv@latest venv -p 3.15 <scratchpad>/venv` (the image's own `uv` only knows a 3.15 beta, where `cryptography` doesn't load), then `uv pip install -r requirements.txt pytest` with `VIRTUAL_ENV` set to it.
- Type hints use built-in generics and `X | None` (`list[str]`, `dict[str, Any] | None`), `datetime.UTC`, and `type Name = ...` for an alias; never `typing.Optional`, `List`, `Dict`, `Tuple` or `Set`.
- Scripts a developer runs (`server/dev/`, `deploy/`, package scripts) work on Windows in PowerShell as well as on Linux, where CI runs them: build paths with `path`/`pathlib`. Commands given to the user to run locally are for PowerShell, each saying which folder it runs from.

## Layering: fix it where you touch it

**On every change, bring the code the change touches in line with these rules**, in the same PR: the functions and imports you edit, not whole files or areas the change doesn't reach. Keep each move behaviour-preserving and covered by the existing tests, and list what moved in the PR description. Never add new code that breaks them. A mechanical sweep (a linter or formatter rewrite across many files) is exempt: say so in the PR's Notes, on a line that starts `Mechanical sweep:`, which the `codebase-review` ledger looks for to leave it out.

- **Routes stay thin**: read the request, call a service, return. Business rules, the schedule and database access live in `services/`.
- **Routes don't import other routes.** Helpers two routes share live in `services/`; configuration lives in `settings.py`.
- **Environment variables are read once, in `settings.py`**, prefixed `LISTBOT_`, never in route, service or `bot/` modules.
- **`services/`, `bot/` and `db/` don't import from `api/` or FastAPI.** Services raise `AppError` (`services/errors.py`), never `HTTPException`; `api/errors.py` turns it into the same JSON. `bot/` knows nothing of runs or the database: `services/sweep.py` calls it and records what happened. `db/` takes no imports from `services/`.
- **Parsers parse**: they fetch and read a website and return what they found; the controller decides what to open and posts. The rules a list must meet live in `bot/helpers/list_validation_methods.py`, and every Reddit call goes through `bot/helpers/reddit.py` (which alone uses `bot/helpers/devvit.py`, the calls to the Devvit app).
- **One owner per transaction**: a service function that opens a connection (`db/session.py`) commits its unit of work once. Helpers that take a connection never commit.

## Working style

- Before changing anything, list every file you'll need and read them in one pass, then make all the edits, then run the tests once.
- Treat all work as a queue of todos: when the user proposes tweaks, changes or corrections, append them to the queue instead of interrupting the current item, and stop only when the whole queue is clear.
- Mistakes are not your fault, so don't apologize: they point to a gap in these instruction files. Describe which instruction (or missing one) caused the mistake and suggest the fix.
- When a change touches posting, the schedule or background work, parsers, migrations, sign-in or access, or CI and deploys, have the `reviewer` subagent, given only the diff and a paragraph of intent, review it with fresh eyes once it's done. This is the one list of when to: the skills refer to it. Check other changes yourself, without a subagent.

## Model & subagent delegation

Work as the lead architect and reviewer: keep the hard reasoning in the main thread, and hand mechanical or noisy work to subagents to save context and quota.

### Stay in the main thread
- Architecture, multi-file refactors with shared state, and tricky debugging.
- Quick, local edits (under ~20 lines) or changes to files already open in the context.
- The final review of any code a subagent wrote, before reporting the work done.

### Delegate to subagents (`.claude/agents/`)
- **`scout` (Haiku):** open-ended searches, tracing call paths across files, reading long logs and test output, summarizing a module. Read-only.
- **`worker` (Sonnet):** well-specified, self-contained work once the design is clear: unit tests, boilerplate, moving one file to an established pattern, running the build or test suites. Run workers side by side only on files that don't overlap.
- **`reviewer` (Opus):** the fresh-eyes review of a finished change of the kinds *Working style* lists, and `release-review`'s second reading, for real bugs and risks. Read-only. Every "sub-agent review" a skill or this file asks for is this one.

### Handoff and verification
1. Subagents have no conversation history: give them the exact file paths, the interfaces and types involved, the rules from this file that apply, and the acceptance criteria.
2. Never trust a subagent's summary of a code change: read the diff (`git diff`) and run the tests before wrapping up. Judge each thing `reviewer` reports against the code before acting on it.
3. When a skill says how to use subagents, the skill wins (`codebase-review` does its own reading, for one).

## Git

- Create branches with the `create-feature-branch` skill: `feature/<desc>` off `origin/develop`. Never commit on `develop` or `main`.
- A cloud session's clone is shallow: run `git fetch --unshallow origin` before comparing branches or reading history, or `develop..main` lists commits develop already has.
- Bring `develop` into a feature or bugfix branch with the `merge-with-develop` skill: it merges `origin/develop`, checks what develop changed against the branch's work, and lists what the branch must change to fit, or why nothing needs to.
- Bring improvements from a sibling repository (every repository of the owner with the `port-improvements` skill, and every app on the tools dashboard) here, or from here to the others, with the `port-improvements` skill: it finds the siblings, then what was merged there (the last 7 days, or `all`), skills and `CLAUDE.md` rules included, measures what each would gain in the others, and on a go-ahead applies them, one branch and PR per repository.
- When a change is done, the `done-message` skill writes its commit message, PR title and description.
- Outside a release, the `codebase-review` skill reviews the code as it stands (all of it, or one area) for what doesn't work as designed, what could be faster and what is written twice, verifies and ranks what it finds, and on a go-ahead fixes it on branches that share no file, one PR each. **Keep it current in the same PR**: a new kind of problem fixed goes in its `checklist.md`, with a check in its `sweep.py` when code can find it; a finding declined or by design in its `decided.md`, with its sweep hits in `reviewed.txt`; and a new background loop, outside service or top-level folder in its reading order and an area of its `coverage.md`.
- Before every release, the `release-review` skill deep-reviews `origin/main..origin/develop` for bugs and risks, with `reviewer` as a second reader and a rehearsal of the upgrade on a made-up record of sweeps (`rehearse_upgrade.py`, beside it), asks which findings to fix, and fixes those on a branch off `develop`. The `release-pr-message` skill then writes the release PR's title, label and description, and warns when the release has no review on record. The rehearsal calls `services/runs.py`, `tests/support.py` and the pages of `tests/test_parsers.py`: a change to what they take or give is made in the script too.
- PRs go into `develop` (squash). Releases go `develop` → `main` (merge commit); `hotfix/` branches may go straight to `main`. `.githooks/pre-push` blocks direct pushes to both (`git config core.hooksPath .githooks`).
- Merging into `main` deploys the API, tags the next version with the client's `web.zip` on its release, and starts the tools dashboard's deploy (`.github/workflows/deploy.yml`).
- No Claude attribution in commits or PRs (`.claude/settings.json` turns it off). A cloud session's GitHub connection still adds a "Generated by Claude Code" footer to a PR's description, and adds it back on every edit: don't retry, ask the user to delete it on GitHub, and keep it out of the squash commit message.
- After opening a PR, don't offer to watch it for CI failures or review comments, and don't subscribe to its activity.

## Saving context

- `README.md` covers setup, usage and deploys. Grep for a heading (`grep -n '^#' README.md`) and read only that section.
- Skip `__pycache__/`, `server/data/` (the record of sweeps), `server/venv/`, `client/node_modules/`, `devvit/node_modules/`, `devvit/dist/`, `.idea/`, `.vs/` and `server/.env` (the Reddit credentials).
