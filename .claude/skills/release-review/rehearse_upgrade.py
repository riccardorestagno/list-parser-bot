"""Rehearses a release's upgrade on a made-up record of sweeps, before it meets the real one.

    <python> .claude/skills/release-review/rehearse_upgrade.py [<main> [<develop>]] [--keep <folder>]

With the server's Python (3.15, with develop's requirements.txt and pytest), from any folder of the repository. The two
commits are origin/main and origin/develop when left out. Each one's own code runs in processes of its own, on data in
a temporary folder, with stand-ins for Reddit and the websites:

1. <main> makes the record: old runs of every kind, then sweeps that post one article per site, then a site that starts
   failing, and a sweep the deploy cuts short. What the dashboard reads of it is noted.
2. <develop> starts on that data, as on the day of the release, then starts again. The rows and the dashboard's answers
   from before and after are compared, and every route is tried without a sign-in.
3. <develop> makes its first sweeps: nothing <main> posted may be posted again, nor a failure the moderator was told of
   told again, and one new article is posted once.

FAIL lines are bugs until shown otherwise, and make it exit with 1. LOOK lines are differences to judge: the release
meant them, or it didn't. It says nothing about the websites' real pages (the parsers read those of
tests/test_parsers.py), about Reddit itself, or about what the made-up record doesn't have.

It never reaches Reddit or a website: the environment's LISTBOT_ settings are dropped, no server/.env is read, any
connection out of this computer is refused, and the app's own schedule stays off.
"""
import argparse
import collections
import io
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import tarfile
import tempfile
from contextlib import closing
from datetime import datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[3]
SHOWN = 12  # differences listed of each kind
OPEN = {"/", "/health"}  # what answers without a sign-in (main.py)

failed = False


def say(kind: str, message: str) -> None:
    global failed
    failed = failed or kind == "FAIL"
    print(f"{kind:<5} {message}")


def listed(kind: str, lines: list[str]) -> None:
    for line in lines[:SHOWN]:
        say(kind, line)
    if len(lines) > SHOWN:
        say(kind, f"... and {len(lines) - SHOWN} more like these")


# ------------------------------------------------------------------------------------------ the steps, from outside

def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("main", nargs="?", default="origin/main")
    parser.add_argument("develop", nargs="?", default="origin/develop")
    parser.add_argument("--keep", type=Path, help="copy the upgraded data to this new folder, to open the dashboard on")
    asked = parser.parse_args()
    if sys.version_info < (3, 15):
        sys.exit(f"This is Python {sys.version.split()[0]}: run it with the server's, 3.15")
    if asked.keep and asked.keep.exists():
        sys.exit(f"{asked.keep} exists already: name a new folder")
    # A Windows process that just ended can hold its database a moment longer
    with tempfile.TemporaryDirectory(prefix="listbot-rehearsal-", ignore_cleanup_errors=True) as work:
        rehearse(Path(work), asked.main, asked.develop, asked.keep)
    print("The rehearsal failed" if failed else "The rehearsal passed: judge the LOOK lines, if any")
    return int(failed)


def rehearse(work: Path, old: str, new: str, keep: Path | None) -> None:
    before_code, after_code = export(old, work / "main"), export(new, work / "develop")
    before, after, again, swept = (work / name for name in ("before", "after", "again", "swept"))
    sample, was, now, told = (work / f"{name}.json" for name in ("sample", "was", "now", "told"))

    if not (step("build", before_code, before, sample) and step("read", before_code, before, was)):
        return say("FAIL", f"{old} couldn't make the sample record: nothing was rehearsed")

    shutil.copytree(before, after)
    if not step("start", after_code, after):
        return say("FAIL", f"{new} doesn't start on {old}'s data")
    say("ok", f"{new} starts on {old}'s data")
    gone, moved = differences(before, after)
    listed("FAIL", gone)
    listed("LOOK", moved)
    if not gone:
        say("ok", "No row or column was lost")
    if keep:
        shutil.copytree(after, keep)

    shutil.copytree(after, again)
    if not step("start", after_code, again):
        say("FAIL", "The second start fails")
    elif moved := [line for kind in differences(after, again) for line in kind]:
        listed("FAIL", [f"A second start changes the data again: {line}" for line in moved])
    else:
        say("ok", "A second start changes nothing")

    if step("read", after_code, again, now):
        compare_answers(load(was), load(now))
    else:
        say("FAIL", "The dashboard's answers couldn't be read after the upgrade")

    shutil.copytree(after, swept)
    if step("sweep", after_code, swept, sample, told):
        for kind, message in load(told):
            say(kind, message)
        listed("FAIL", [f"The first sweeps lose what was recorded: {line}" for line in differences(after, swept)[0]])
    else:
        say("FAIL", f"{new} can't sweep on the upgraded data")


def load(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def export(ref: str, to: Path) -> Path:
    """The commit's server, as it was committed: nothing of the checkout's own changes, settings or data."""
    packed = subprocess.run(["git", "archive", ref, "server"], cwd=ROOT, check=True, stdout=subprocess.PIPE).stdout
    with tarfile.open(fileobj=io.BytesIO(packed)) as archive:
        archive.extractall(to, filter="data")
    return to / "server"


def step(name: str, code: Path, data: Path, *files: Path) -> bool:
    # None of this computer's settings: no Reddit account may be found, nor the schedule turned on
    env = {key: value for key, value in os.environ.items() if not key.upper().startswith(("LISTBOT_", "PYTHON"))}
    env |= {"LISTBOT_ENV_FILE": "", "LISTBOT_DATA_DIR": str(data), "LISTBOT_SCHEDULE_ENABLED": "false",
            "LISTBOT_AUTH_DISABLED": "false", "PYTHONUTF8": "1"}
    done = subprocess.run([sys.executable, "-W", "ignore", str(Path(__file__).resolve()), "--step", name, str(code),
                           *map(str, files)], cwd=code, env=env, capture_output=True, text=True, encoding="utf-8",
                          errors="replace")
    if done.returncode:
        print((done.stdout + done.stderr)[-3000:])
    return done.returncode == 0


# -------------------------------------------------------------------------------------------------- what's compared

def tables(data: Path) -> dict[str, dict]:
    """Each table's rows, by primary key, or by their place where there's none."""
    out = {}
    with closing(sqlite3.connect(data / "runs.db")) as conn:
        conn.row_factory = sqlite3.Row
        names = [row["name"] for row in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'"
                                                     " AND name NOT LIKE 'sqlite_%'")]
        for name in names:
            keys = [column["name"] for column in conn.execute(f'PRAGMA table_info("{name}")') if column["pk"]]
            out[name] = {tuple(row[key] for key in keys) or (place,): dict(row)
                         for place, row in enumerate(conn.execute(f'SELECT * FROM "{name}"'))}
    return out


def differences(old: Path, new: Path) -> tuple[list[str], list[str]]:
    """What's gone, then what's added or changed. New tables and columns aren't differences: a release adds some."""
    gone, moved = [], []
    now = tables(new)
    for table, rows in tables(old).items():
        if table not in now:
            gone.append(f"Table {table} is gone, with {len(rows)} rows")
            continue
        kept = now[table]
        lost = [key for key in rows if key not in kept]
        if lost:
            gone.append(f"{len(lost)} of {len(rows)} rows of {table} are gone, e.g. {lost[0]}")
        if added := len(kept) - len(rows) + len(lost):
            moved.append(f"{added} rows added to {table}")
        changed, example = collections.Counter(), {}
        for key in rows.keys() & kept.keys():
            for column, value in rows[key].items():
                if column not in kept[key]:
                    changed[column, "is gone"] += 1
                elif kept[key][column] != value:
                    changed[column, "changed"] += 1
                    example.setdefault(column, f": {short(value)} -> {short(kept[key][column])}")
        for (column, what), count in changed.items():
            (gone if what == "is gone" else moved).append(
                f"{table}.{column} {what} in {count} rows{example.get(column, '')}")
    return gone, moved


def short(value) -> str:
    text = repr(value)
    return text if len(text) <= 60 else f"{text[:57]}..."


def compare_answers(was: dict, now: dict) -> None:
    refused, changed = [], {}
    for path, (_, body) in was["answers"].items():
        status, answer = now["answers"].get(path, (404, "no such route"))
        if status >= 300:
            refused.append(f"GET {path} answers {status}: {short(answer)}")
            continue
        for where, what in changes(body, answer):
            changed.setdefault((path, where, what.split(":")[0]), []).append(what)
    listed("FAIL", refused)
    listed("LOOK", [f"GET {path} {where or 'the answer'} {examples[0]}  ({len(examples)} like it)"
                    for (path, where, _), examples in changed.items()])
    say("ok", f"{len(was['answers']) - len(refused)} of the {len(was['answers'])} answers the dashboard could read still come")
    listed("FAIL", [f"{route} answers {status} without a sign-in" for route, status in now["signed_out"].items()
                    if status != 401])


def changes(was, now, where: str = ""):
    """Where the new answer isn't the old one. A field that was added isn't told: the released client ignores it."""
    if isinstance(was, dict) and isinstance(now, dict):
        for key, value in was.items():
            if key in now:
                yield from changes(value, now[key], f"{where}.{key}")
            else:
                yield f"{where}.{key}", "is gone"
    elif isinstance(was, list) and isinstance(now, list):
        if len(was) != len(now):
            yield where, f"has another length: {len(was)} -> {len(now)}"
        else:
            for one, other in zip(was, now, strict=True):
                yield from changes(one, other, f"{where}[]")
    elif was != now:
        yield where, f"changed: {short(was)} -> {short(now)}"


# ------------------------------------------------------------------------- the steps, inside the release's own code

reached = []  # the hosts the code under rehearsal tried to connect to


def stay_home(event: str, args: tuple) -> None:
    """Refuses every connection out of this computer, whatever the code under rehearsal tries."""
    if event == "socket.getaddrinfo":
        host = args[0]
    elif event in ("socket.connect", "socket.sendto") and isinstance(args[1], tuple):
        host = args[1][0]
    else:
        return
    if host not in (None, "localhost", "127.0.0.1", "::1"):
        reached.append(host)
        raise RuntimeError(f"The rehearsal reached for {host}: it must stay on this computer")


def inside(name: str, code: str, *files: str) -> None:
    sys.addaudithook(stay_home)
    sys.path[:0] = [code, str(Path(code) / "tests")]
    from support import PUBLIC_KEY_PEM, make_token

    os.environ["LISTBOT_AUTH_PUBLIC_KEY"] = PUBLIC_KEY_PEM  # read by settings.py, when main is imported
    from fastapi.testclient import TestClient

    from main import app

    # Entering the client is a start of the server: it brings the database up to date
    with TestClient(app, raise_server_exceptions=False) as client:
        if name == "build":
            build(Path(files[0]))
        elif name == "read":
            read(client, app, {"Authorization": f"Bearer {make_token()}"}, Path(files[0]))
        elif name == "sweep":
            first_sweeps(load(Path(files[0])), Path(files[1]))
    if reached:  # refused, but the code may have taken it for a site out of reach
        sys.exit(f"Tried to reach {', '.join(map(str, reached))}")


def read(client, app, signed_in: dict[str, str], to: Path) -> None:
    """Every answer that needs nothing but a sign-in, and what each route says to someone without one."""
    answers, signed_out = {}, {}
    for path, methods in app.openapi()["paths"].items():
        for method, route in methods.items():
            if path not in OPEN:
                refused = client.request(method.upper(), path.replace("{", "").replace("}", ""))
                signed_out[f"{method.upper()} {path}"] = refused.status_code
            if method == "get" and not any(parameter["required"] for parameter in route.get("parameters", [])):
                response = client.get(path, headers=signed_in)
                is_json = response.headers.get("content-type", "").startswith("application/json")
                answers[path] = (response.status_code, response.json() if is_json else response.text[:200])
    to.write_text(json.dumps({"answers": answers, "signed_out": signed_out}), encoding="utf-8")


def outside_world(pages: dict[str, str], listing: list) -> SimpleNamespace:
    """The stand-ins a sweep meets: these pages for the websites, these posts for the subreddit's (newest first).
    A page nobody made is a site out of reach."""
    import bot.controller as controller
    import bot.helpers.list_validation_methods as lvm
    import bot.helpers.reddit as reddit_helper
    import requests
    from support import fake_reddit

    def page(link):
        if link not in pages:
            raise requests.exceptions.ConnectionError(f"The rehearsal has no page for {link}")
        return pages[link].encode()

    reddit = fake_reddit(listing)
    lvm.page = page
    controller.connect_to_reddit = reddit_helper.connect_to_reddit = lambda: reddit
    reddit_helper.connect_with_praw = lambda: reddit  # the insights and the moderator's messages
    controller.pause_before_each_article = 0
    return reddit


def sweep_once(reddit, listing: list) -> tuple[dict, list]:
    """A sweep as the schedule runs it: its run, and the posts it made, which join the subreddit's."""
    from services import runs
    from services.sweep import run_sweep
    from support import reddit_post

    before = len(reddit.submitted)
    run = runs.get_run(run_sweep())
    made = reddit.submitted[before:]
    for post in made:
        listing.insert(0, reddit_post(post.flair, post.selftext, reddit_id=f"made{len(listing)}", hours_old=0))
    return run, made


def article_links() -> dict[str, list[str]]:
    """The links each site's parser finds in its archive; none when it can't read it."""
    from bot.controller import PARSERS
    from bot.helpers.enums import convert_enum_to_string

    links = {}
    for website, parser in PARSERS.items():
        try:
            links[convert_enum_to_string(website)] = [article.link for article in parser.find_articles()]
        except Exception as error:
            print(f"{website}: {error}")
            links[convert_enum_to_string(website)] = []
    return links


def build(to: Path) -> None:
    """The record as the released code writes it, and the Reddit and websites it was made from, for the next release."""
    from bot.config import active_sites
    from bot.helpers.post import Post
    from db.session import connect
    from schemas.enums import RunStatus
    from services import runs
    from support import reddit_post
    from test_parsers import SITES, TITLE, list_page, publish

    # Old runs: one from before each site's result was kept, one Reddit cut short, one that posted for each post
    now, sites = runs.utc_now(), active_sites()
    oldest = runs.start_run(now - timedelta(days=30))
    runs.finish_run(oldest, RunStatus.FAILED, sites[:1], error="ValueError: The page changed", error_details="Traceback")
    with closing(connect()) as conn:
        conn.execute("UPDATE runs SET site_errors = NULL WHERE id = ?", (oldest,))
        conn.commit()
    runs.finish_run(runs.start_run(now - timedelta(days=29)), RunStatus.UNREACHABLE, [],
                    error="Reddit answered with HTTP 503")
    listing = []
    for number in range(2 * len(sites)):
        site, link, days = sites[number % len(sites)], f"https://example.com/old-{number}", 20 - number
        post = reddit_post(site, f"1. Owls\n\n[Link to article]({link})", reddit_id=f"old{number}", score=1 + number * 3,
                           comments=number, hours_old=24 * days)
        listing.insert(0, post)
        runs.finish_run(runs.start_run(now - timedelta(days=days)), RunStatus.POSTED, [site],
                        post=Post(site, post.title, link, f"https://www.reddit.com{post.permalink}"))

    # Then sweeps, which post each site's article, one at a time, until nothing is new
    web = SimpleNamespace(pages={})
    for site in SITES:
        publish(web, site, {"/owls": TITLE}, {"/owls": list_page(site)})
    reddit = outside_world(web.pages, listing)
    links = article_links()
    posted = [sweep_once(reddit, listing)[0]["status"] for _ in range(len(sites) + 1)]
    assert posted == ["posted"] * len(sites) + ["nothing-new"], posted

    # A site whose page changed, which the moderator hears of; and the sweep the deploy cuts short
    broken = next(site for site in SITES if site.name in sites)
    good, web.pages[broken.archive] = web.pages[broken.archive], broken.archive_page("")
    sweep_once(reddit, listing)
    assert len(reddit.messages) == 1, reddit.messages
    runs.start_run()

    to.write_text(json.dumps({
        "pages": web.pages, "listing": [vars(post) for post in listing], "links": links,
        "last_started": runs.last_started_at().isoformat(),
        "broken": {"site": broken.name, "archive": broken.archive, "mended": good},
    }), encoding="utf-8")


def first_sweeps(sample: dict, to: Path) -> None:
    """The release's first sweeps, on the subreddit and the pages the released code left."""
    from services import runs
    from services.scheduler import Scheduler, scheduler
    from test_parsers import SITES, TITLE, list_page, publish

    told = []
    pages, broken = sample["pages"], sample["broken"]
    listing = [SimpleNamespace(**post) for post in sample["listing"]]
    reddit = outside_world(pages, listing)

    # A schedule of the rehearsal's own, which only notes its sweeps: the app's is never started
    last, interval = datetime.fromisoformat(sample["last_started"]), scheduler.interval
    early = []
    schedule = Scheduler(interval, lambda: early.append(runs.utc_now()))
    schedule.start()
    due = schedule.next_run_at
    schedule.stop()
    told.append(("ok", "The schedule keeps its gap over the release")
                if due >= last + interval and not early else
                ("FAIL", f"The first sweep comes {min([due, *early]) - last} after the last one began, not {interval}"))
    if left := [run["id"] for run in runs.list_runs(100) if run["status"] == "running"]:
        told.append(("FAIL", f"The sweep the deploy cut short still shows as running: run {left[0]}"))

    def reposted(run: dict, made: list) -> list[tuple[str, str]]:
        problems = [("FAIL", f"A sweep posts what was posted before the release: {post.flair}, {post.selftext[-80:]!r}")
                    for post in made]
        if run["error"]:
            problems.append(("FAIL", f"A sweep on the upgraded data fails: {run['error']}"))
        return problems

    run, made = sweep_once(reddit, listing)
    problems = reposted(run, made)
    if any(f"{broken['site']} failed" in text for _, _, text in reddit.messages):
        problems.append(("FAIL", f"The moderator is told again that {broken['site']} fails"))
    pages[broken["archive"]] = broken["mended"]
    now = article_links()
    for site, links in sample["links"].items():
        if not now.get(site):
            told.append(("LOOK", f"{site}'s parser no longer reads the page the released one read: check by hand that"
                                 " its article links stay as they were, or it posts again what it posted"))
        elif now[site] != links:
            problems.append(("FAIL", f"{site}'s article links changed, so it posts again what it posted:"
                                     f" {links[0]} -> {now[site][0]}"))
    # Until nothing is new, or a sweep a site: each posts one article at most
    for _ in SITES:
        run, made = sweep_once(reddit, listing)
        problems += reposted(run, made)
        if not made:
            break
    told += problems or [("ok", "Nothing posted before the release is posted again, no failure is told twice")]

    site = next((site for site in SITES if site.name in run["sites_searched"]), None)
    if site is None:
        told.append(("FAIL", "No site is searched, so whether a new article is posted once wasn't tried"))
        return to.write_text(json.dumps(told), encoding="utf-8")
    publish(SimpleNamespace(pages=pages), site, {"/new-owls": TITLE}, {"/new-owls": list_page(site)})
    first, made = sweep_once(reddit, listing)
    _, more = sweep_once(reddit, listing)
    links = [f"({site.link('/new-owls')})" in post.selftext for post in made + more]
    told.append(("ok", "A new article is posted once, and recorded") if links == [True] and first["status"] == "posted"
                else ("FAIL", f"A new article is posted {len(links)} times, and its run is {first['status']}"))
    to.write_text(json.dumps(told), encoding="utf-8")


if __name__ == "__main__":
    if sys.argv[1:2] == ["--step"]:
        inside(*sys.argv[2:])
    else:
        sys.exit(main())
