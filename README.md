# List Parser Bot

A Reddit bot that posts list articles to [r/buzzfeedbot](https://www.reddit.com/r/buzzfeedbot).
It reads the latest articles of Business Insider, BuzzFeed, Cracked and Screen Rant, finds the
lists (a number in the title), and posts the title and every point of the list as a text
post, so nobody has to click through to read them.

It runs as an API on Azure that sweeps the sites every 90 minutes, and a small page on the
tools dashboard, at **https://www.riccardorestagno.com/tools/list-parser-bot/**, shows the
latest sweeps: what each posted, or why it didn't.

## How it runs

Each **sweep** goes through the sites in turn and stops at the first that has a list
article not posted yet. It reads the subreddit's latest 100 posts once, at the start, and
never opens an article one of them already links to. Those posts also set the order: each
site gets a share of the turns that grows with the upvotes and comments its posts earned
(those older than a day, the flairs saying which site's), and keeps at least 10%; the site
furthest behind its share of the latest 20 posts goes first. With no engagement to go by,
the sites simply take turns (`server/bot/helpers/engagement.py`). Each sweep keeps what it
read of the bot's posts, and the page shows each site's share and averages, the best posts,
and each post's upvotes and comments under its sweep. Which sites are read,
their archive pages (BuzzFeed's RSS feed) and the words that keep an article out are in `server/bot/config.py`.

The API sweeps on a **schedule** (`server/services/scheduler.py`): a thread in the API's
process starts one every `LISTBOT_SWEEP_MINUTES` (90), timed from the start of the last
one, so a restart or a deploy neither sweeps early nor skips one. App Service's Always On
keeps the API, and so the schedule, running. Every sweep is recorded in a small SQLite
database (`runs.db`), which the page reads; the latest 500 are kept.

Each site is searched on its own, so one that fails doesn't stop the others:

  - **A site couldn't be reached** (a 429 or 5xx, a 406 from a firewall turning
    the bot away for a while, a connection error or a timeout): it's
    noted against that site, and the next sweep tries it again.
  - **A site is failing** (an error page such as 403 or 404, an archive page with no
    articles on it because its HTML changed, or a parser error): it's noted with its
    traceback, and the moderator gets a Reddit message.
  - **Reddit couldn't be reached** (500, 502 or 503, a connection error or a timeout): the
    sweep stops, and the next one tries again. **Anything else** that stops the sweep is
    recorded with its traceback, and the moderator gets a Reddit message.

The moderator hears once when something starts failing, not on every sweep after: the
sweeps where it couldn't be reached in between don't count. The page marks each site whose
latest search went wrong, since when, until a sweep finds it working again.

## Insights

The page shows the subreddit's visits, members, posts and comments over the past 7 or 30 days,
each against as many days before, like the first four numbers of Reddit's own Insights page.
After each sweep, the API reads the subreddit day by day and keeps the last 90 days
(`server/services/insights.py`):

  - **Visits**, average daily unique visitors and who **joined** come from the subreddit's
    traffic, which Reddit only gives a moderator's account, a day or two late.
  - **Members** is the subreddit's count now. Reddit doesn't say how many **left**: that, and the
    change, come from the counts kept each day, so they show 7 (or 30) days after the first sweep
    that kept one.
  - **Posts** and **comments** are those still up a few days after, and **removed** what the
    moderation log says was taken down in the period.

Only full days count, in UTC, so the numbers can differ a little from Reddit's page. A number
Reddit doesn't give shows as a dash, or is left out. To see what Reddit gives right now, without
posting or recording anything:

```bash
cd server
python -m dev.insights
```

## Quick Start

### Server

Needs Python 3.15 (`lazy import` doesn't parse on older versions): `uv python install 3.15`, or python.org.

```bash
cd server
py -3.15 -m venv venv             # or: python3.15 -m venv venv
venv\Scripts\activate             # or: source venv/bin/activate
pip install -r requirements.txt

# The Reddit account, and sign-in turned off on your own computer
copy .env.example .env            # or: cp .env.example .env, then fill in LISTBOT_REDDIT_*

python main.py                    # API on http://localhost:8002, docs at /docs
```

The API doesn't sweep on your computer unless `LISTBOT_SCHEDULE_ENABLED=true` is in
`server/.env`: sweeping posts to Reddit. To sweep once, now:

```bash
cd server
python -m dev.sweep --dry-run     # finds what it would post, posts and records nothing
python -m dev.sweep               # posts it, and records the run like the schedule does
python -m dev.sweep --dry-run --site Cracked   # one site alone, without posting
```

### Client

```bash
cd client
yarn install
yarn dev                          # http://localhost:5175, /api proxied to the API on :8002
```

## Tests

```bash
cd server && python -m pytest -q       # server tests (pip install pytest first)
cd client && yarn test --run           # client tests (vitest)
cd client && yarn build                # type-check + build; CI runs this
cd devvit && yarn test --run           # the Devvit app's tests
```

The tests never reach Reddit or the sites: the sweep is replaced with stand-ins.

## Branches and releases

Work goes on a `feature/<desc>` branch off `develop`, and into `develop` through a
pull request (squash). A release is a pull request from `develop` into `main`
(merge commit); an urgent fix can go from a `hotfix/` branch straight into `main`.
`.githooks/pre-push` refuses direct pushes to either; turn it on once per clone:

```bash
git config core.hooksPath .githooks
```

  - **CI** (`.github/workflows/ci.yml`) runs the server and client tests and the
    build on every pull request into `develop` or `main`, and fails a pull request
    into `main` that doesn't come from `develop` or `hotfix/`.
  - **Deploy** (`.github/workflows/deploy.yml`) runs on every push to `main`:
    it tests and builds, deploys `server/` to the API, then tags the commit with the
    next version and publishes a GitHub Release with the build of `client/` attached
    (`web.zip`). Then it asks the tools dashboard to deploy the site, which puts
    that build in place. A release from `develop` raises the minor number, a
    `hotfix/` the patch, and a pull request labelled `release:major` the major.
  - **Dependabot** opens weekly update pull requests into `develop`, for versions at least 5 days old (14 for a major).

## The Devvit app

Reddit ends the public Data API, which the bot uses through PRAW, in March 2027. `devvit/` is the
app that takes its place: it runs on Reddit, and the API asks it to read the subreddit and to
post. The plan, what's done and what Reddit must allow first are in
[docs/devvit-port.md](docs/devvit-port.md).

```bash
cd devvit
yarn install
yarn test --run                   # never reaches Reddit
yarn build                        # type-check + build
```

It's off until `LISTBOT_REDDIT_THROUGH=devvit`: until then the API uses PRAW alone. It uses one of
the two at a time, and never falls back on the other when one fails. With the app, the page
has no visits and doesn't say who joined or left (Reddit doesn't give an app those), comments are
counted from the day after the app is installed, and failures go to the subreddit's modmail rather
than in a private message.

To try it, once Reddit has granted the app External Endpoints, in PowerShell from `devvit\`:

```powershell
yarn devvit login                 # not npx devvit: yarn's launcher for it doesn't run on Windows
yarn devvit upload                # adds the app to your Reddit developer account, and makes a private test subreddit
yarn devvit playtest              # installs it there and shows its logs
```

`name` in `devvit/devvit.json` must be the app's name at developers.reddit.com. Make a token in the
app's Developer Settings, put it in `server/.env` with the test subreddit's address (see
`server/.env.example`), then, in PowerShell from `server\` with the virtual environment on:

```powershell
python -m dev.sweep --dry-run     # reads the test subreddit through the app, posts nothing
python -m dev.insights            # the insights the app gives
python -m dev.sweep               # posts there
```

## Sign-in

People sign in on the tools dashboard ([riccardorestagno/tools-dashboard](https://github.com/riccardorestagno/tools-dashboard)),
at `/tools/login`, and open this app from `/tools/dashboard`. The dashboard keeps a token in
the browser under `tools.token`; this app sends it with every request
(`client/src/utils/api.ts: apiFetch`). The API checks it with the dashboard's public key
(`server/services/auth.py`): genuine, unexpired, and naming `list-parser-bot`, which the
dashboard gives only to accounts that have the app. Without it the API answers 401 and the
page sends you to sign in, coming back here afterwards.

Who may use the app is decided on the dashboard: `python -m dev.accounts grant EMAIL list-parser-bot`
there. Its `docs/apps.md` is the contract this app follows.

`/` and `/health` need no sign-in: App Service's Always On calls `/`.

## Deploying to Azure

  - **Page**: the site belongs to the tools dashboard, which deploys it to Azure Static
    Web Apps with this app's latest `web.zip` at `/tools/list-parser-bot/`.
  - **API**: Azure App Service, Python 3.15 (`list-parser-bot-prod-api`), at
    `https://list-parser-bot-prod-api.azurewebsites.net`. It sweeps on the schedule; the
    record of sweeps lives in `/home/data`, which outlives redeploys.

Once, from the repository root in PowerShell (needs the Azure CLI, signed in with `az login`),
after the tools dashboard's API is deployed, with the Reddit account in `server/.env`:

```powershell
powershell -ExecutionPolicy Bypass -File deploy\azure\provision.ps1     # the API, the dashboard's sign-in key, the Reddit account
powershell -ExecutionPolicy Bypass -File deploy\azure\setup-github.ps1  # lets deploy.yml sign in to Azure
```

`setup-github.ps1` prints `AZURE_CLIENT_ID`, `AZURE_TENANT_ID` and
`AZURE_SUBSCRIPTION_ID`: add them to the repository's Actions **variables**
(they're identifiers, not secrets). Then add the Actions **secret**
`DASHBOARD_DISPATCH_TOKEN`: a [fine-grained token](https://github.com/settings/personal-access-tokens/new)
with only `riccardorestagno/tools-dashboard` and **Contents: read and write**, so each
deploy can start the site's. It expires; make a new one when it does. From then on,
merging into `main` deploys. `deploy\azure\deploy.ps1` deploys the API from your
computer instead.

The tools dashboard lists the app in its `server/apps.json`, and its secret `APPS_READ_TOKEN`
needs this repository added (**Contents: read**) to download `web.zip`.

Once the first deploy is live, stop the bot running anywhere else (the old Docker
container), or both will post.

If the dashboard's signing key changes, or the Reddit account's password does, run
`provision.ps1` again: it fetches the new public key and sends what's in `server/.env`.
Until then, every request is refused, or every sweep fails.

The API runs on the tools dashboard's App Service plan, `tools-prod-plan`, which every tool
shares; this repository has no plan of its own.

**Release one app at a time.** A deploy restarts its API, and on the shared B1 plan a restart is
heavy: when several apps deploy together, each API takes minutes to start. By default Azure gives up
after 230 seconds (`Container did not respond to startup probe`) and starts it again, and the
retries keep the plan busy for all of them; every API now has 20 minutes
(`WEBSITES_CONTAINER_START_TIME_LIMIT`, `provision.ps1`). Still, merge release pull requests a few
minutes apart, each after the one before is live. If several deploys fail at once, start the failing
APIs one at a time before reading any one error as the cause (the tools dashboard's README, *When
several deploys fail at once*, has the commands): on 26 November 2026 six deploys failed together,
with errors that looked like a broken build and a broken start, and every API came up once started
alone.

**The API must stay on one instance.** Each instance runs its own schedule, so two would both
post, and its SQLite database sits on `/home`, a network share where two writers lock each other
out or corrupt it. The plan has per-site scaling on, so other tools can scale out while
`provision.ps1` pins this app to one instance (`siteConfig.numberOfWorkers=1`). With per-site
scaling off, the script refuses to run if the plan can have more than one instance, and warns
otherwise.

### Environment Variables

Every setting is optional but the Reddit account; put them in `server/.env` (see
`server/.env.example`).

| Variable | Default | Purpose |
| -------- | ------- | ------- |
| `LISTBOT_REDDIT_CLIENT_ID`, `_CLIENT_SECRET`, `_USER_AGENT`, `_USERNAME`, `_PASSWORD` | empty | The Reddit account the bot posts as (a "script" app at https://www.reddit.com/prefs/apps) |
| `LISTBOT_REDDIT_THROUGH` | `praw` | `devvit` reads the subreddit and posts through the app in `devvit/`, as the app's account |
| `LISTBOT_DEVVIT_URL` | empty | The app's address for the subreddit: `https://<app>-<subreddit id>-external.devvit.net` |
| `LISTBOT_DEVVIT_TOKEN` | empty | A token made in the app's Developer Settings. A secret |
| `LISTBOT_SCHEDULE_ENABLED` | `false` | `true` sweeps on the schedule, posting to Reddit: the deployed API |
| `LISTBOT_SWEEP_MINUTES` | `90` | Minutes from the start of one sweep to the start of the next |
| `LISTBOT_DATA_DIR` | `server/data` | Where the record of sweeps lives |
| `LISTBOT_ALLOWED_ORIGINS` | `http://localhost:5175,http://127.0.0.1:5175` | Origins allowed to call the API |
| `LISTBOT_API_DOCS` | `true` | `false` hides `/docs` and `/redoc` |
| `LISTBOT_AUTH_PUBLIC_KEY` | empty | The tools dashboard's public key (its `/auth/public-key`); line breaks may be written `\n` |
| `LISTBOT_AUTH_ISSUER` | `riccardorestagno.com/tools` | Who signs the tokens; the dashboard's `/auth/public-key` says |
| `LISTBOT_AUTH_DISABLED` | `false` | `true` lets every request through: development only, never deployed. Without it or a key, every request is refused |

The client reads `VITE_API_URL` (the API's address; a relative `/api` when
unset) and `VITE_BASE_PATH` (where it's served; `/` when unset).

## Author

Rick Restagno
