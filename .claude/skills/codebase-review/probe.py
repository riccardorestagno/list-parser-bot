"""pytest plugin for the codebase review, loaded by `sweep.py tests` (`-p probe`), which reads what it records.

While the server tests run, it records three things the code alone doesn't show:
- the event loop held for more than 20 ms (blocking work in an `async def`, or an import paid on first use);
- queries whose plan scans a table they filter on (an index missing, as the database itself sees it), with the
  routes that ran them;
- the queries each request makes, per route, so a route whose count grows with the data stands out.

The server uses `sqlite3` itself, so queries are seen by wrapping `sqlite3.connect` (`db/session.py` looks it up on
each call) and tracing each connection; `tests/conftest.py` wraps it again, around this. The plans are asked for
when the tests end, on a connection of the probe's own: asking inside the trace would run SQL in the middle of the
test's own statement. It writes its files into REVIEW_PROBE_DIR when the session ends; without that variable it does
nothing. Nothing it does may fail a request or a test: every step is guarded. One thing it can't guard: asyncio's debug
mode, which times the callbacks, also refuses a non-thread-safe call from another thread, so after changing the
server's threads, check the tests pass with the probe as without it (SKILL.md, *Keeping this skill current*).
"""
import asyncio.base_events
import contextvars
import json
import logging
import os
import re
import sqlite3
from pathlib import Path

from fastapi import routing as fastapi_routing
from starlette import routing

OUT = os.environ.get("REVIEW_PROBE_DIR")
SLOW_SECONDS = 0.02
COUNTED = re.compile(r"\s*(SELECT|INSERT|UPDATE|DELETE|WITH|REPLACE)\b", re.I)  # not BEGIN, COMMIT or PRAGMA

_stalls: list[dict] = []
_selects: dict[str, dict] = {}  # statement with its values taken out: {"sql", "database", "routes"}
_routes: dict[str, list[int]] = {}
_queries: contextvars.ContextVar[list[int] | None] = contextvars.ContextVar("review_probe_queries", default=None)
_route: contextvars.ContextVar[str] = contextvars.ContextVar("review_probe_route", default="(no request)")
_connect = sqlite3.connect


class _Stalls(logging.Handler):
    def emit(self, record: logging.LogRecord) -> None:
        message = record.getMessage()
        if found := re.search(r" took ([\d.]+) seconds", message):
            _stalls.append({"seconds": float(found[1]), "test": os.environ.get("PYTEST_CURRENT_TEST", "?")})


def _watch_the_loop() -> None:
    made = asyncio.base_events.BaseEventLoop.__init__

    def __init__(self, *args, **kwargs):
        made(self, *args, **kwargs)
        self.set_debug(True)
        self.slow_callback_duration = SLOW_SECONDS

    asyncio.base_events.BaseEventLoop.__init__ = __init__
    log = logging.getLogger("asyncio")
    log.addHandler(_Stalls())
    log.setLevel(logging.WARNING)


def _shape(statement: str) -> str:
    """The statement without its values (the trace gives them written in), so each query is planned once."""
    return re.sub(r"'(?:[^']|'')*'|\b\d+(\.\d+)?\b", "?", " ".join(statement.split()))


def _trace(database: str):
    def seen(statement: str) -> None:
        try:
            if not COUNTED.match(statement):
                return
            if (box := _queries.get()) is not None:
                box[0] += 1
            if re.match(r"\s*SELECT\b", statement, re.I) and re.search(r"\bWHERE\b", statement, re.I):
                entry = _selects.setdefault(_shape(statement), {"sql": statement, "database": database, "routes": []})
                if _route.get() not in entry["routes"]:
                    entry["routes"].append(_route.get())
        except Exception:  # never the test's problem
            pass
    return seen


def _watch_the_queries() -> None:
    def connect(database, *args, **kwargs):
        conn = _connect(database, *args, **kwargs)
        try:
            conn.set_trace_callback(_trace(os.fspath(database)))
        except Exception:
            pass
        return conn

    sqlite3.connect = connect


def _plans() -> list[dict]:
    """Each filtered SELECT whose plan scans a table, asked of its database now the tests are done."""
    scans = []
    for entry in _selects.values():
        try:
            # Read-only: a database the tests deleted isn't made again, empty
            conn = _connect(Path(entry["database"]).resolve().as_uri() + "?mode=ro", uri=True)
            try:
                plan = conn.execute("EXPLAIN QUERY PLAN " + entry["sql"]).fetchall()
            finally:
                conn.close()
        except Exception:  # a database gone, or a statement EXPLAIN can't take: no finding
            continue
        found = [row[-1] for row in plan if re.fullmatch(r"SCAN \w+", row[-1])]
        if found:
            scans.append({"sql": " ".join(entry["sql"].split()), "plan": "; ".join(found), "routes": entry["routes"]})
    return scans


def _watch_the_routes() -> None:
    """Counts the queries of each request, from its route's handler down (the dependencies run inside it). A sync
    route runs in a worker thread, which gets a copy of this context: the count still lands in the request's box."""
    def counting(handle):
        async def wrapper(self, scope, receive, send):
            if _queries.get() is not None:  # a route inside a route: count into the outer one
                return await handle(self, scope, receive, send)
            route = f"{scope.get('method', '?')} {getattr(self, 'path', '?')} ({_name(self)})"
            box = [0]
            tokens = _queries.set(box), _route.set(route)
            try:
                await handle(self, scope, receive, send)
            finally:
                _queries.reset(tokens[0])
                _route.reset(tokens[1])
                _routes.setdefault(route, []).append(box[0])
        return wrapper

    routing.Route.handle = counting(routing.Route.handle)
    fastapi_routing.APIRoute.handle = counting(fastapi_routing.APIRoute.handle)


def _name(route) -> str:
    """`module.function` of a route's handler."""
    endpoint = getattr(route, "endpoint", None)
    if endpoint is None:
        return str(getattr(route, "name", "?"))
    module = str(getattr(endpoint, "__module__", "") or "").rsplit(".", 1)[-1]
    return f"{module}.{getattr(endpoint, '__name__', type(endpoint).__name__)}"


def pytest_configure(config) -> None:
    if OUT:
        _watch_the_loop()
        _watch_the_queries()
        _watch_the_routes()


def pytest_sessionfinish(session) -> None:
    if not OUT or not (_stalls or _selects or _routes):
        return
    pid = os.getpid()
    with open(os.path.join(OUT, f"stall-{pid}.jsonl"), "w", encoding="utf-8") as out:
        out.writelines(json.dumps(stall) + "\n" for stall in _stalls)
    with open(os.path.join(OUT, f"scan-{pid}.jsonl"), "w", encoding="utf-8") as out:
        out.writelines(json.dumps(scan) + "\n" for scan in _plans())
    with open(os.path.join(OUT, f"routes-{pid}.json"), "w", encoding="utf-8") as out:
        json.dump(_routes, out)
