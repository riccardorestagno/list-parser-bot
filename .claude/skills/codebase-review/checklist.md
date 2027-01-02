# What a codebase review looks for

Step 3 of `SKILL.md`. Each line is a kind of problem this codebase has had or could have: look for the kind everywhere, not only where it was found. A narrowed review reads the parts that apply to it.

The name in brackets finds a kind's candidates: a `sweep.py` check, or a part of `sweep.py tests`' output. *(rough)* ones turn up more that's fine. Kinds with no name are found by reading. A function named here is the pattern to follow.

## In this repository especially

**Posting and the schedule**
- **Anything that could post twice, or post when it shouldn't** [`unasked-post`]: the earlier-post check skipped on some path, two sweeps at once, the schedule running when `LISTBOT_SCHEDULE_ENABLED` is off, a test or a hand-run parser that reaches Reddit.
- **The gap between sweeps lost over a restart, or a failure reported to the moderator every sweep instead of once**: looking back for "already told" passes over the sweeps that say nothing either way (cut short by a restart, or the site or Reddit out of reach), as `runs.sweep_failed_before` and `runs.sites_failing_before` do.
- **One site's failure stopping the others**: each site's search is caught on its own in `bot/controller.py`'s `sweep`, and only Reddit failing ends a sweep. A site that never posts stays first in the order, so an error that escaped its search would end every sweep.
- **A thread and a request sharing state** without a lock: the scheduler's thread writes while a route reads.

**Fetching the websites**
- **A parser that no longer respects its limit or its pause** between fetches, or fetches more than it reads: a page fetched again for a second reader (read it once and hand the soup to both, as BuzzFeed's `get_article_list_text` does), or an article opened before checking whether it was posted.
- **A failure that reads as "nothing new"** [`fetch-bypass`]: a fetch that doesn't check the HTTP status, or an archive page that matches no articles. `soup_session` raises on an error page and the controller raises `NoArticlesFound` on an empty archive. An article page that's gone is passed over instead (`is_gone`), or one deleted article would fail its site every sweep.
- **A request no browser would send** [`fetch-bypass`]: every page goes through `lvm._session`, which asks as Chrome does. A fetch that bypasses it, or headers that name two different browsers, can get a 403 or 406 from a site's firewall. Where a site turns away the server's address whatever it sends, that counts as out of reach (`SITE_TEMPORARY_STATUSES`), not as failing.
- **Repeated work per article** [`client-per-call`]: a Reddit connection, a subreddit listing or an HTTP session per check. One connection and one listing per sweep, one session for every page.
- **A connection kept from one sweep to the next** [`kept-connection`]: Azure silently forgets a connection idle for 4 minutes, so a request sent on it is never answered and reads as a timeout. `sweep` closes its connections however it ends (`lvm.close_connections`); anything else kept open between sweeps needs the same.

**Reading what was fetched**
- **A feed read as HTML** [`feed-as-html`]: `html.parser` loses the address in each item's `<link>`, so every article reads as linkless. Read a feed with `lvm.feed_session`, never `soup_session`.
- **A check that answers differently each time, or guesses on too little** [`random-seed`]: a library that picks a random seed per call, or a language or similarity check run on a few words. Fix the seed, and judge only what's long enough to judge, as `is_english_title` does.
- **A list rule that matches text anywhere instead of where it belongs** [`unanchored-number`]: a number looked for with `in` (the "1." in "11." or "$1.99"), or a list handled line by line where an item can run over several. Anchor the pattern and compare the whole sequence, as `is_correctly_formatted_list` and `put_list_in_order` do.

**Secrets and scraped text**
- **A credential or token in a log, an error detail or a response** [`secret-out`].
- **Scraped text shown unescaped** on the dashboard [`client-unescaped`].

## Not working as designed

- **Blocking work on the event loop** [`async-blocking`, `tests`: event loop held]: an `async def` route or loop that queries SQLite, reads or writes a file, or calls something synchronous holds every other request meanwhile. `def` routes run on threads and are fine. The check follows calls into the server's own sync functions however deep, and leaves out the app's lifespan, which runs before the first request.
- **Check, then write, with nothing between to stop a second request** [`check-then-insert` *(rough)*]: a `SELECT` then an `INSERT`, a count then a record. Needs a unique index, a conditional `UPDATE`, or a lock.
- **A read that writes** [`get-commits`]: a GET route that commits, itself or in the service it calls.
- **Memory read before it's bounded** [`unbounded-read` *(rough)*]: an upload read whole before its size is checked, a table loaded whole to count it, rows fetched with no `LIMIT`.
- **In-memory state that only grows** [`growing-state`, `ruff` PLW0603]: a module-level dict keyed by something a visitor chooses (an email, an address).
- **The client treating every failure as one kind** [`client-catch` *(rough)*, `client-fetch`]: a `catch` that signs out, clears state or redirects on a 5xx or a dropped connection as it would on a 401. Also a dropped connection shown in the browser's own words ("Failed to fetch"): a bare `fetch` past `apiFetch`, or `apiFetch`'s own outside its `try`.
- **A failure the page shows only inside something closed**: a section that starts closed, or a tooltip. What stops the bot as a whole is said at the top of the page too, as `RunsPage` does with `stoppedSweep`: the message to the moderator goes through Reddit, so it can't be counted on when Reddit refuses the bot.
- **Bytes read as text** [`client-bytes`]: `atob` gives one character per byte, so a name with an accent in a token comes out garbled. Decode the bytes with `TextDecoder`, as `readPerson` does.
- **A connection or cursor left open** on an error path, or a transaction left uncommitted across a slow call [`tests`: warnings].
- **Days counted in the wrong time zone** [`utc-date`, `ruff` DTZ005]: `.date()` on a UTC time where the local day is meant.
- **What ruff's chosen rules catch** [`ruff`]: a closure over a loop variable that changes before it runs (B023), a `zip` that silently stops at the shorter list (B905), a request with no timeout, which would hold up every sweep after it (S113), a task nothing keeps a reference to (RUF006), SQL built from strings (S608).
- **A layering rule broken in a way that causes a bug** [`layering`], not only one that's untidy: see `CLAUDE.md`'s *Layering*. The check reads off the imports and calls: a route importing a route or reaching the database, `services/`, `bot/` or `db/` importing FastAPI, `bot/` importing runs or the database, a Reddit call or `praw` outside `bot/helpers/reddit.py`, a parser reaching Reddit, the environment read outside `settings.py`, a helper handed a connection that commits it.

## Inefficiencies

- **A heavy import at startup that only some work uses** [`tests`: slowest packages], or **an import inside a function** [`import-in-function`], a circular one included: a `lazy import` / `lazy from` at the module's top instead, with no module-level use of the name. `tests/test_startup.py` holds it (the bot stays out of the API's start).
- **One query per row** [`tests`: queries per request]: `.execute(` inside a loop, in a list route or what serializes its rows.
- **A filter the index can't serve** [`unindexable-filter`]: a function around the column (`lower(x)`, `strftime(...)`), `LIKE '%x'`.
- **A missing index** on a column filtered or grouped on every page load [`tests`: queries that scan].
- **A new HTTP client or connection per outgoing call** [`client-per-call`]: a TLS handshake each time.
- **The same work repeated by requests a page sends together**, or sequential round trips the client could send together.
- **CI** downloading or rebuilding what a cache could keep, or steps that run when nothing they test changed. `ci.yml` is also called by `deploy.yml`, where everything must still run.

## Duplication

Only what must change together counts: the same rule, query or sequence in two places, where changing one and not the other would be a bug. Code that merely looks alike, two short lines repeated, or tests that spell out their own setup are not findings. `sweep.py clones` lists blocks copied word for word, which is rarely how these look: most are found by reading, then by grepping a distinctive line of one copy for the others.

- **The same query or rule in two services**: one of them owns it and the other calls it.
- **The same few lines repeated with one word changed**: one function with that word as its argument.
- **A serializer or helper two routes each have their own copy of**, or one route importing it from another [`layering`]: it lives in `services/`.
- **A rule kept on both sides**, server and client: these can't be merged, so check the two still agree and that each names the other.
- **The two ways the API is deployed** [`deploy-twins`]: `deploy.yml` (on merge) and `deploy/azure/deploy.ps1` with `common.ps1` (by hand) run the same Azure CLI steps, so a fix to one is owed to the other. The check compares the options both pass to the same `az` command; the rest (the health check waiting for the new version) is read.
- **Client screens repeating a fetch, a form or a dialog** that a shared hook or component already has, or should.

Where the shared version goes follows *Layering*. Say how many copies there are and what differs between them. A merge that needs flags to cover the differences is worse than the copies: say so and leave them.
