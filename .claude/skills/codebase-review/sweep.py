"""Candidates for the codebase review, found by code rather than by reading.

Each check is a kind of problem from checklist.md. A hit prints as `path:line scope@hash: detail` under its
check's name: it's a candidate to judge, not a finding. One judged fine goes in reviewed.txt as
`path check scope@hash  why`, and stays quiet until its function changes (the hash is the function's code).

    python .claude/skills/codebase-review/sweep.py           static checks (any Python 3.12+, no packages)
    python .claude/skills/codebase-review/sweep.py tests     the server tests with probe.py, coverage, import times
    python .claude/skills/codebase-review/sweep.py changes   what changed per area since coverage.md's commits
    python .claude/skills/codebase-review/sweep.py clones    blocks of 8+ lines written twice (optional)

Paths are found from this file, so it runs from any folder, in PowerShell as on Linux; a copy of it must sit at the
same place in the checkout it reviews. The test run's own files (coverage, the probe's records, the bytecode, the
server's data folder for the import timing) go to a temporary folder, so nothing is left for git to see.
"""
import argparse
import ast
import collections
import fnmatch
import functools
import hashlib
import itertools
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import NamedTuple

SKILL = Path(__file__).resolve().parent
ROOT = SKILL.parents[2]
SERVER = ROOT / "server"
CLIENT = ROOT / "client" / "src"
REVIEWED = SKILL / "reviewed.txt"
LEDGER = SKILL / "coverage.md"

# This codebase's own names. A sibling repository adapting this script changes these, not the checks.
SKIP_DIRS = {"venv", ".venv", "tests", "data", "__pycache__", "node_modules"}  # dev/ is checked: it posts by hand
SETTINGS = "settings.py"  # the one module that reads environment variables
REDDIT_HOME = "bot/helpers/reddit.py"  # every Reddit call goes through it (CLAUDE.md's Layering)
FETCH_HOME = "bot/helpers/list_validation_methods.py"  # every page is fetched by its session, as a browser asks
CONFIG = "bot/config.py"  # the archive links the parsers import
DB = re.compile(r"(^|\.)(conn|connection|cursor|db)$")  # names a connection goes by
CONNECT = {"connect", "sqlite3.connect"}  # how a connection is opened (db/session.py)
POSTS = {"post_to_reddit", "submit", "post_list"}  # what posts to Reddit (messaging the moderator isn't posting)
SECRET = re.compile(r"(secret|password|token|credential|client_id|public_key|private_key)", re.I)
# The API deployed two ways, by GitHub and by hand, running the same Azure CLI steps in bash and in PowerShell
DEPLOY_TWINS = [".github/workflows/deploy.yml", "deploy/azure/deploy.ps1", "deploy/azure/common.ps1"]
RUFF_TARGET = "py315"
RUFF_RULES = "ASYNC,B023,B905,S113,S608,PLW0603,RUF006,DTZ005"
COVERED = ["api", "services", "bot", "db"]  # what coverage measures
DATA_ENV = "LISTBOT_DATA_DIR"  # where the server keeps its data, pointed at a temporary folder to time its start
QUIET_ENV = {"LISTBOT_ENV_FILE": "", "LISTBOT_SCHEDULE_ENABLED": "false"}  # no .env, no schedule, while timing it
RISKY = [  # files whose untested lines `tests` lists: posting, the schedule, the record of sweeps, sign-in
    "bot/controller.py", "bot/helpers/reddit.py", "bot/helpers/devvit.py",
    "bot/helpers/list_validation_methods.py", "services/sweep.py", "services/scheduler.py", "services/runs.py", "services/auth.py", "api/auth.py", "services/engagement.py",
    "services/insights.py", "bot/helpers/engagement.py",
]
FIX = re.compile(r"\b(fix|race|leak|double|twice|wrong|broken|lost|stuck|stop|keep|failing|out of reach|"
                 r"review findings|review fixes)", re.I)
MECHANICAL = re.compile(r"^\W*mechanical sweep:", re.I | re.M)  # a sweep PR's Notes line (CLAUDE.md's Layering)
NOT_REVIEWED = re.compile(r"(^|/)(tests|data)/|\.test\.|\.(md|json|lock|svg|png|ico|txt)$")

KINDS = {  # name: the group of checklist.md it belongs to
    "unasked-post": "this repository", "secret-out": "this repository", "fetch-bypass": "this repository",
    "kept-connection": "this repository", "feed-as-html": "this repository", "random-seed": "this repository",
    "unanchored-number": "this repository",
    "async-blocking": "design", "check-then-insert": "design (rough)", "get-commits": "design",
    "unbounded-read": "design (rough)", "growing-state": "design", "client-catch": "design (rough)",
    "client-fetch": "design", "client-bytes": "design", "client-unescaped": "this repository",
    "utc-date": "design", "layering": "design",
    "import-in-function": "speed", "unindexable-filter": "speed", "client-per-call": "speed",
    "deploy-twins": "duplication", "ruff": "various",
}


class Hit(NamedTuple):
    path: str
    line: int
    kind: str
    scope: str
    digest: str
    detail: str


def digest(text: str) -> str:
    lines = (line.strip() for line in text.splitlines())
    kept = "\n".join(line for line in lines if line and not line.startswith(("#", "//")))
    return hashlib.sha1(kept.encode()).hexdigest()[:8]


# ---------------------------------------------------------------------------------------------------- Python files

class Module:
    """A parsed server module, with the function each line belongs to."""

    LAZY = re.compile(r"^(\s*)lazy (?=import |from )", re.M)

    def __init__(self, path: Path):
        self.path = path
        self.rel = path.relative_to(SERVER).as_posix()
        self.source = path.read_text(encoding="utf-8")
        self.lines = self.source.splitlines()
        # Older Pythons can't parse `lazy import`; dropping the word keeps every line where it was
        source = self.LAZY.sub(r"\1", self.source) if sys.version_info < (3, 15) else self.source
        self.tree = ast.parse(source)
        self.functions: list[tuple[int, int, str, ast.AST]] = []
        self._collect(self.tree, "")

    def _collect(self, node: ast.AST, prefix: str) -> None:
        for child in ast.iter_child_nodes(node):
            if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                name = prefix + child.name
                if not isinstance(child, ast.ClassDef):
                    self.functions.append((child.lineno, child.end_lineno or child.lineno, name, child))
                self._collect(child, name + ".")
            else:
                self._collect(child, prefix)

    def scope(self, line: int) -> tuple[str, str]:
        """The innermost function around a line and the hash of its code, or the line's own at module level."""
        around = [f for f in self.functions if f[0] <= line <= f[1]]
        if not around:
            return "<module>", digest(self.lines[line - 1])
        start, end, name, _ = max(around, key=lambda f: f[0])
        return name, digest("\n".join(self.lines[start - 1:end]))

    def hit(self, line: int, kind: str, detail: str) -> Hit:
        scope, code = self.scope(line)
        return Hit(self.rel, line, kind, scope, code, " ".join(detail.split())[:110])


def python_modules() -> list[Module]:
    modules = []
    for path in sorted(SERVER.rglob("*.py")):
        if SKIP_DIRS & set(path.relative_to(SERVER).parts[:-1]):
            continue
        try:
            modules.append(Module(path))
        except SyntaxError as error:
            print(f"{path.relative_to(ROOT).as_posix()}:{error.lineno} not parsed: {error.msg}")
    return modules


def own_nodes(function: ast.AST):
    """Every node of a function's body, not those of the functions, lambdas and classes inside it."""
    stack = list(ast.iter_child_nodes(function))
    while stack:
        node = stack.pop()
        yield node
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda, ast.ClassDef)):
            stack.extend(ast.iter_child_nodes(node))


def text(node: ast.AST) -> str:
    return ast.unparse(node)


def method(call: ast.AST) -> tuple[str, str] | None:
    """(receiver, method) of a call like `conn.execute(...)`."""
    if isinstance(call, ast.Call) and isinstance(call.func, ast.Attribute):
        return text(call.func.value), call.func.attr
    return None


def callee(call: ast.Call) -> str:
    """The last name of what a call calls: `runs.list_runs(...)` is `list_runs`."""
    return text(call.func).split(".")[-1]


def calls(function: ast.AST) -> list[ast.Call]:
    return sorted((n for n in own_nodes(function) if isinstance(n, ast.Call)), key=lambda n: (n.lineno, n.col_offset))


def strings(node: ast.AST) -> str:
    """The literal text inside an expression: an SQL statement, even one built from parts."""
    return " ".join(n.value for n in ast.walk(node) if isinstance(n, ast.Constant) and isinstance(n.value, str))


def sql_of(call: ast.Call) -> str | None:
    """The SQL an `execute` call runs, when it's written out."""
    found = method(call)
    if found and found[1] in {"execute", "executemany"} and call.args:
        return strings(call.args[0]) or None
    return None


DB_METHODS = {"execute", "executemany", "executescript", "commit", "rollback", "fetchone", "fetchall"}
BLOCKING = re.compile(r"^(open|shutil\.\w+|time\.sleep|requests\.\w+|subprocess\.\w+|os\.(remove|replace|listdir|"
                      r"scandir|walk|unlink)|sqlite3\.connect|connect|praw\.Reddit|(lvm\.)?(page|soup_session|"
                      r"feed_session)|_session\.\w+)$")
PATH_IO = {"read_text", "read_bytes", "write_text", "write_bytes", "unlink", "rmdir", "iterdir", "rglob", "mkdir"}


def blocking(call: ast.Call) -> bool:
    found = method(call)
    if found and found[1] in DB_METHODS and DB.search(found[0]):
        return True
    if found and found[1] in PATH_IO:
        return True
    return bool(BLOCKING.match(text(call.func)))


def blocking_functions(modules: list[Module]) -> dict[str, str]:
    """name: where it blocks in the end, for the server's sync functions that block: on their own (the database, a
    file, the network), or through another of them they call, however deep (`bot_status` -> `runs.site_problems` ->
    `site_history`). A name two modules define is left out: a call to it can't be told apart."""
    seen = collections.Counter(name.split(".")[-1] for m in modules for _, _, name, _ in m.functions)
    sync = {name.split(".")[-1]: (f"{m.rel}: {name}", function) for m in modules for _, _, name, function in m.functions
            if isinstance(function, ast.FunctionDef) and seen[name.split(".")[-1]] == 1}
    found = {short: where for short, (where, function) in sync.items() if any(blocking(c) for c in calls(function))}
    grew = True
    while grew:
        grew = False
        for short, (_, function) in sync.items():
            through = short not in found and next((callee(c) for c in calls(function) if callee(c) in found), None)
            if through:
                found[short], grew = found[through], True
    return found


def check_async_blocking(m: Module, blockers: dict[str, str]) -> list[Hit]:
    """An `async def` that blocks, itself or through the server's sync functions it calls. Not the app's lifespan: it
    runs before the first request and after the last, holding up no one."""
    lifespans = {text(k.value) for n in ast.walk(m.tree) if isinstance(n, ast.Call) for k in n.keywords
                 if k.arg == "lifespan"}
    hits = []
    for _, _, name, function in m.functions:
        if isinstance(function, ast.AsyncFunctionDef) and name not in lifespans:
            found = [c for c in calls(function) if blocking(c) or callee(c) in blockers]
            if found:
                first = found[0]
                through = f" (blocks in {blockers[callee(first)]})" if callee(first) in blockers else ""
                hits.append(m.hit(first.lineno, "async-blocking",
                                  f"{len(found)} blocking call(s), first: {text(first)[:60]}{through}"))
    return hits


def past_a_dry_run(function: ast.AST) -> set[int]:
    """The nodes reached only when posting was asked for: what follows an `if not create_post:` (or `if dry_run:`)
    that always leaves, in the same block."""
    reached = set()
    for node in [function, *own_nodes(function)]:
        for block in (getattr(node, name, None) for name in ("body", "orelse", "finalbody")):
            if not isinstance(block, list):  # a lambda's or a conditional expression's body is one node
                continue
            stop = next((i for i, s in enumerate(block) if isinstance(s, ast.If)
                         and text(s.test) in {"not create_post", "dry_run"}
                         and isinstance(s.body[-1], (ast.Return, ast.Raise, ast.Continue, ast.Break))), len(block))
            reached.update(id(n) for s in block[stop + 1:] for n in ast.walk(s))
    return reached


def check_function_shapes(m: Module, committers: set[str]) -> list[Hit]:
    """The checks that look at the calls inside one function."""
    hits = []
    for _, _, name, function in m.functions:
        found = calls(function)
        body = text(function)
        loops = [n for n in own_nodes(function) if isinstance(n, (ast.For, ast.While, ast.comprehension))]
        in_loop = {id(c) for loop in loops for c in ast.walk(loop) if isinstance(c, ast.Call)}
        # Check, then write: a SELECT on a table, then an INSERT into it, with nothing to stop a second caller
        selects = [(c, re.search(r"\bFROM\s+(\w+)", s, re.I)) for c in found if (s := sql_of(c))
                   and re.match(r"\s*SELECT\b", s, re.I)]
        for lookup, table in selects:
            insert = next((c for c in found if table and c.lineno > lookup.lineno and (s := sql_of(c))
                           and re.search(rf"\bINSERT\s+INTO\s+{table[1]}\b", s, re.I)
                           and not re.search(r"\bOR\s+(IGNORE|REPLACE)\b|ON\s+CONFLICT", s, re.I)), None)
            if insert and "IntegrityError" not in body and "BEGIN IMMEDIATE" not in body.upper():
                hits.append(m.hit(lookup.lineno, "check-then-insert",
                                  f"reads {table[1]}, then inserts into it at line {insert.lineno}"))
                break
        # A read that writes: a GET route that commits, itself or in the service function it calls
        if any(isinstance(d, ast.Call) and isinstance(d.func, ast.Attribute) and d.func.attr == "get"
               and re.search(r"(router|app)$", text(d.func.value)) for d in getattr(function, "decorator_list", [])):
            commit = next((c for c in found if (method(c) and method(c)[1] == "commit") or callee(c) in committers),
                          None)
            if commit:
                hits.append(m.hit(commit.lineno, "get-commits", f"GET route {name} commits: {text(commit)[:60]}"))
        # Something posting to Reddit where nothing asked it to: the controller posts only under `if create_post`, or
        # past an `if not create_post: return`
        gated = {id(n) for g in own_nodes(function) if isinstance(g, (ast.If, ast.IfExp))
                 and re.search(r"create_post|dry_run", text(g.test)) for n in ast.walk(g)} | past_a_dry_run(function)
        for c in found:
            if callee(c) in POSTS and m.rel != REDDIT_HOME and id(c) not in gated:
                hits.append(m.hit(c.lineno, "unasked-post", f"{text(c.func)}() with no create_post to stop it"))
        # A credential in a log line, an error or a print
        for c in found:
            if text(c.func).split(".")[0] in {"print", "log", "logging", "logger"} or \
                    callee(c).endswith(("Error", "Exception")) or callee(c) in {"AppError", "HTTPException"}:
                named = [text(n) for arg in [*c.args, *(k.value for k in c.keywords)] for n in ast.walk(arg)
                         if isinstance(n, (ast.Name, ast.Attribute)) and SECRET.search(text(n).split(".")[-1])]
                if named:
                    hits.append(m.hit(c.lineno, "secret-out", f"{callee(c)}() is given {named[0]}"))
        # A page fetched without the shared session (as a browser asks), or without checking its status
        for c in found:
            func = text(c.func)
            if m.rel.startswith("bot/") and m.rel != FETCH_HOME and re.match(r"(requests|httpx|urllib\.request)\.",
                                                                              func):
                hits.append(m.hit(c.lineno, "fetch-bypass", f"{func}() bypasses lvm's session and its headers"))
            elif m.rel.startswith("bot/") and method(c) and method(c)[1] in {"get", "post", "request"} \
                    and re.search(r"session|requests", method(c)[0].split(".")[-1], re.I) \
                    and not re.search(r"raise_for_status|status_code", body):
                hits.append(m.hit(c.lineno, "fetch-bypass", f"{func}(): the status isn't checked, an error page "
                                                             f"reads as a quiet day"))
        # An import inside a function, where CLAUDE.md wants a `lazy import` at the top
        imports = [n for n in own_nodes(function) if isinstance(n, (ast.Import, ast.ImportFrom))]
        if imports:
            hits.append(m.hit(imports[0].lineno, "import-in-function", m.lines[imports[0].lineno - 1].strip()))
        # A new client for each call: a TLS handshake (and for Reddit a sign-in) each time
        for c in found:
            if CLIENT_MADE.match(text(c.func)) and not name.split(".")[-1].startswith("connect") \
                    and m.rel != FETCH_HOME:
                hits.append(m.hit(c.lineno, "client-per-call", f"{text(c.func)}() inside {name}"))
            elif id(c) in in_loop and callee(c) in PER_SWEEP:
                hits.append(m.hit(c.lineno, "client-per-call", f"{text(c.func)}() inside a loop: once per sweep"))
    return hits


CLIENT_MADE = re.compile(r"^(httpx\.(Async)?Client|requests\.Session|aiohttp\.ClientSession|praw\.Reddit|"
                         r"(httpx|requests)\.(get|post|put|patch|delete|request))$")
PER_SWEEP = {"connect_to_reddit", "recent_posts", "Session", "Reddit"}  # once per sweep, never per site or article


def check_unbounded_read(m: Module) -> list[Hit]:
    hits = []
    # A statement built in a variable first (`query = "SELECT ..."`, then `query += ...`): its parts, by name
    built = collections.defaultdict(str)
    for node in ast.walk(m.tree):
        if isinstance(node, (ast.Assign, ast.AugAssign)):
            for target in (node.targets if isinstance(node, ast.Assign) else [node.target]):
                if isinstance(target, ast.Name):
                    built[target.id] += " " + strings(node.value)
    for node in ast.walk(m.tree):
        if isinstance(node, ast.Await) and method(node.value) and method(node.value)[1] == "read" \
                and not node.value.args:
            hits.append(m.hit(node.lineno, "unbounded-read", f"{text(node)[:60]}: whole upload read before a check"))
        elif isinstance(node, ast.Call) and method(node) and method(node)[1] == "fetchall" \
                and isinstance(node.func, ast.Attribute) and isinstance(node.func.value, ast.Call):
            given = node.func.value.args[0] if node.func.value.args else None
            names = [built[n.id] for n in ast.walk(given) if isinstance(n, ast.Name)] if given else []
            sql = " ".join([*names, sql_of(node.func.value) or ""]).strip()
            if not re.search(r"\bLIMIT\b", sql, re.I):
                hits.append(m.hit(node.lineno, "unbounded-read", f"every row of {sql[:60]!r}: no LIMIT"))
    return hits


def check_growing_state(m: Module) -> list[Hit]:
    """Module-level dicts, sets and lists that functions add to and nothing takes from."""
    made = {}
    for node in m.tree.body:
        target = node.targets[0] if isinstance(node, ast.Assign) and len(node.targets) == 1 else \
            node.target if isinstance(node, ast.AnnAssign) else None
        value = getattr(node, "value", None)
        if isinstance(target, ast.Name) and (isinstance(value, (ast.Dict, ast.Set, ast.List)) or (
                isinstance(value, ast.Call) and text(value.func).split(".")[-1]
                in {"dict", "set", "list", "defaultdict", "OrderedDict", "Counter", "deque"}
                and not any(k.arg == "maxlen" for k in value.keywords))):
            made[target.id] = node.lineno
    if not made:
        return []
    grows, shrinks = collections.defaultdict(set), set()
    for _, _, name, function in m.functions:
        for node in own_nodes(function):
            if isinstance(node, ast.Subscript) and isinstance(node.ctx, ast.Store) and text(node.value) in made:
                grows[text(node.value)].add(name)
            elif isinstance(node, ast.Delete):
                shrinks.update(text(t.value) for t in node.targets if isinstance(t, ast.Subscript))
            elif isinstance(node, ast.Global):
                shrinks.update(node.names)  # rebound inside a function: emptied or replaced there
            elif found := method(node):
                if found[0] in made and found[1] in {"add", "append", "setdefault", "update", "extend", "insert",
                                                     "appendleft"}:
                    grows[found[0]].add(name)
                elif found[0] in made and found[1] in {"pop", "popitem", "clear", "remove", "discard", "popleft"}:
                    shrinks.add(found[0])
    return [m.hit(made[n], "growing-state", f"{n} grows in {', '.join(sorted(by))}; nothing takes from it")
            for n, by in grows.items() if n not in shrinks]


def check_module_state(m: Module, values: dict[str, str]) -> list[Hit]:
    """What a module keeps or sets up once: connections kept between sweeps, seeds, feeds read as HTML."""
    hits = []
    links = config_links(m, values)
    # A client made once at import, never closed: kept from one sweep to the next, past what Azure's NAT remembers
    for node in m.tree.body:
        if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name) \
                and isinstance(node.value, ast.Call) and CLIENT_MADE.match(text(node.value.func)):
            held = node.targets[0].id
            if not re.search(rf"\b{held}\.close\(", m.source):
                hits.append(m.hit(node.lineno, "kept-connection", f"{held} is never closed: its connections outlive "
                                                                   f"the sweep"))
    # langdetect guesses with a new random seed each call unless it's fixed
    if re.search(r"from langdetect import .*\bdetect|langdetect\.detect", m.source) \
            and not re.search(r"DetectorFactory\.seed\s*=", m.source):
        line = next(i for i, l in enumerate(m.lines, 1) if "langdetect" in l)
        hits.append(m.hit(line, "random-seed", "langdetect without DetectorFactory.seed: a different answer each time"))
    # A list number looked for anywhere in the text: the "1." in "11." or "$1.99". A number with its dot is built
    # (`str(n) + '.'`, `f"{n}."`), maybe kept in a list first, then looked for with `in`
    numbered = lambda value: isinstance(value, (ast.BinOp, ast.JoinedStr)) and strings(value).endswith(".") \
        and any(not isinstance(n, ast.Constant) for n in ast.walk(value) if isinstance(n, (ast.Name, ast.Call)))
    for *_, function in m.functions:
        dotted = set()
        for _ in range(2):  # a name, then the comprehension that walks a list of them
            for node in own_nodes(function):
                if isinstance(node, ast.Assign) and numbered(node.value):
                    dotted.update(text(t) for t in node.targets)
                elif (found := method(node)) and found[1] in {"append", "add"} and node.args \
                        and numbered(node.args[0]):
                    dotted.add(found[0])
                elif isinstance(node, (ast.comprehension, ast.For)) and text(node.iter) in dotted:
                    dotted.add(text(node.target))
        for node in own_nodes(function):
            if isinstance(node, ast.Compare) and any(isinstance(op, (ast.In, ast.NotIn)) for op in node.ops) \
                    and (numbered(node.left) or text(node.left) in dotted):
                hits.append(m.hit(node.lineno, "unanchored-number",
                                  f"{text(node)[:70]}: matches inside other numbers"))
    for node in ast.walk(m.tree):
        if isinstance(node, ast.Call) and text(node.func) in {"re.search", "re.findall", "re.finditer",
                                                               "re.compile", "re.sub", "re.split"} \
                and node.args and isinstance(node.args[0], ast.Constant) and isinstance(node.args[0].value, str):
            pattern = node.args[0].value
            if re.search(r"\\d\+?\)?\\\.", pattern) and not (pattern.startswith(("^", "(?m)^")) and re.search(r"MULTILINE|re\.M\b|\(\?m\)", text(node))) \
                    and "(?=" not in pattern:
                hits.append(m.hit(node.lineno, "unanchored-number", f"{pattern!r}: not anchored to a line's start"))
    # A feed read by BeautifulSoup's HTML parser, which drops each item's <link>
    for node in ast.walk(m.tree):
        if isinstance(node, ast.Call) and callee(node) in {"soup_session", "BeautifulSoup"} and node.args:
            given = text(node.args[0])
            link = links.get(given, given)
            if re.search(r"\.xml\b|\brss\b|/feed\b|feed\.", link, re.I):
                hits.append(m.hit(node.lineno, "feed-as-html", f"{callee(node)}({given}) reads {link[:50]} as HTML"))
    return hits


def config_values(modules: list[Module]) -> dict[str, str]:
    """bot/config.py's text constants: the archive links."""
    config = next((m for m in modules if m.rel == CONFIG), None)
    if config is None:
        return {}
    return {n.targets[0].id: n.value.value for n in config.tree.body if isinstance(n, ast.Assign)
            and isinstance(n.targets[0], ast.Name) and isinstance(n.value, ast.Constant)
            and isinstance(n.value.value, str)}


def config_links(m: Module, values: dict[str, str]) -> dict[str, str]:
    """The links a module's names stand for, under the names it imports them as (each parser's `archive_link`)."""
    links = dict(values)
    for node in ast.walk(m.tree):
        if isinstance(node, ast.ImportFrom) and node.module == CONFIG[:-3].replace("/", "."):
            for alias in node.names:
                if alias.name in values:
                    links[alias.asname or alias.name] = values[alias.name]
    return links


def check_calls(m: Module) -> list[Hit]:
    hits = []
    for node in ast.walk(m.tree):
        if not isinstance(node, ast.Call):
            continue
        name = callee(node)
        # Days counted in UTC: `.date()` on an aware or UTC time, where the local day is meant
        if name == "date" and not node.args and isinstance(node.func, ast.Attribute):
            of = text(node.func.value)
            if re.search(r"utcnow\(\)|now\(\w+|_at$|utc_now\(\)", of):
                hits.append(m.hit(node.lineno, "utc-date", f"{of[:60]}.date(): the UTC day, not the local one"))
        # Filters an index can't serve: a function around the column, LIKE '%x'
        elif sql := sql_of(node):
            where = re.split(r"\bWHERE\b", sql, maxsplit=1, flags=re.I)
            if len(where) > 1 and re.search(r"\b(lower|upper|strftime|date|substr|json_extract)\s*\(|LIKE\s+'%",
                                            where[1], re.I):
                hits.append(m.hit(node.lineno, "unindexable-filter", sql[:80]))
    return hits


def check_layering(m: Module) -> list[Hit]:
    """The Layering rules that can be read off the imports and calls. One hit per file and rule."""
    rules: dict[str, list[int]] = collections.defaultdict(list)
    layer = m.rel.split("/")[0]
    for node in ast.walk(m.tree):
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            names = [node.module or ""] if isinstance(node, ast.ImportFrom) else [a.name for a in node.names]
            for name in names:
                root = name.split(".")[0]
                if m.rel.startswith("api/routes/") and name.startswith("api.routes") \
                        and not m.rel.endswith("__init__.py"):
                    rules["a route imports a route"].append(node.lineno)
                if layer in {"services", "bot", "db"} and root in {"api", "fastapi", "starlette"}:
                    rules[f"{layer}/ imports {root}"].append(node.lineno)
                if layer == "db" and root == "services":
                    rules["db/ imports services"].append(node.lineno)
                if layer == "bot" and root in {"services", "db", "api"}:
                    rules[f"bot/ imports {root}: the bot knows nothing of runs"].append(node.lineno)
                if root == "praw" and m.rel != REDDIT_HOME:
                    rules["praw outside bot/helpers/reddit.py"].append(node.lineno)
                if m.rel.startswith("bot/parsers/") and name in {"bot.helpers.reddit", "praw"}:
                    rules["a parser reaches Reddit: parsers parse"].append(node.lineno)
        elif isinstance(node, (ast.Attribute, ast.Call)) and m.rel != SETTINGS:
            if re.fullmatch(r"os\.(environ|getenv)", text(node.func if isinstance(node, ast.Call) else node)):
                rules["reads the environment outside settings.py"].append(node.lineno)
        if isinstance(node, ast.Call) and m.rel.startswith("api/") and (text(node.func) in CONNECT or (
                method(node) and method(node)[1] in DB_METHODS and DB.search(method(node)[0]))):
            rules["api/ reaches the database: routes call services"].append(node.lineno)
        if isinstance(node, ast.Call) and m.rel != REDDIT_HOME and method(node) \
                and method(node)[1] in {"submit", "redditor", "subreddit"}:
            rules["a Reddit call outside bot/helpers/reddit.py"].append(node.lineno)
    # One owner per transaction: a helper handed a connection doesn't commit
    for _, _, name, function in m.functions:
        params = {a.arg for a in function.args.args}
        if params & {"conn", "connection"} and any(method(c) and method(c)[1] == "commit" for c in calls(function)):
            rules[f"{name} takes a connection and commits it"].append(function.lineno)
    return [m.hit(lines[0], "layering", f"{rule}" + (f" ({len(set(lines))} places)" if len(set(lines)) > 1 else ""))
            for rule, lines in rules.items()]


def check_client() -> list[Hit]:
    """The client's: `catch` handlers that sign out or leave whatever failed, bare fetches, bytes read as text,
    HTML written unescaped."""
    hits = []
    leaves = re.compile(r"\bsignOut\(|sendToSignIn\(|removeItem\(\s*TOKEN|location\.(href|assign|replace)")
    for path in sorted(CLIENT.rglob("*.ts*")):
        if ".test." in path.name:
            continue
        source = path.read_text(encoding="utf-8")
        rel = path.relative_to(ROOT).as_posix()
        line_of = lambda at: source.count("\n", 0, at) + 1
        for match in re.finditer(r"catch\s*(\([^)]*\))?\s*\{|\.catch\(", source):
            body = _block(source, match.end() - 1) if match.group(0).endswith("{") else source[match.end():][:300]
            if leaves.search(body) and not re.search(r"status|instanceof|401", body):
                hits.append(Hit(rel, line_of(match.start()), "client-catch", "-", digest(body),
                                "a failure signs out or leaves the page whatever its kind"))
        tries = [found.end() - 1 for found in re.finditer(r"\btry\s*\{", source)]
        for match in re.finditer(r"(?<![\w.])fetch\(", source):
            line = digest(source.splitlines()[line_of(match.start()) - 1])
            if not rel.endswith("utils/api.ts"):
                hits.append(Hit(rel, line_of(match.start()), "client-fetch", "-", line,
                                "a bare fetch: no token, no plain words for a dropped connection"))
            elif not any(start < match.start() < start + len(_block(source, start)) for start in tries):
                # apiFetch's own: outside a try, a dropped connection rejects in the browser's words ("Failed to fetch")
                hits.append(Hit(rel, line_of(match.start()), "client-fetch", "-", line,
                                "fetch outside a try: a dropped connection shows in the browser's own words"))
        if "atob(" in source and "TextDecoder" not in source:
            at = source.index("atob(")
            hits.append(Hit(rel, line_of(at), "client-bytes", "-", digest(source.splitlines()[line_of(at) - 1]),
                            "atob's bytes read as text: UTF-8 claims come out garbled"))
        for match in re.finditer(r"dangerouslySetInnerHTML|\.innerHTML\s*=|\.outerHTML\s*=", source):
            hits.append(Hit(rel, line_of(match.start()), "client-unescaped", "-",
                            digest(source.splitlines()[line_of(match.start()) - 1]),
                            "HTML written as given: scraped text must be escaped"))
    return hits


def _block(source: str, start: int) -> str:
    depth = 0
    for i in range(start, min(len(source), start + 4000)):
        depth += {"{": 1, "}": -1}.get(source[i], 0)
        if depth == 0:
            return source[start:i + 1]
    return source[start:start + 4000]


def check_deploy_twins() -> list[Hit]:
    """An Azure CLI command the deploy workflow and the deploy scripts both run, with different options: a fix made to
    one way of deploying and owed to the other (#10 made the upload asynchronous in deploy.yml alone)."""
    used: dict[str, dict[str, tuple[str, int, set[str], str]]] = collections.defaultdict(dict)  # side: command: use
    for rel in DEPLOY_TWINS:
        if not (ROOT / rel).exists():
            continue
        lines = (ROOT / rel).read_text(encoding="utf-8").splitlines()
        side = "workflow" if rel.endswith(".yml") else "scripts"
        i = 0
        while i < len(lines):
            start, command = i, lines[i]
            while command.rstrip().endswith(("`", "\\")) and i + 1 < len(lines):  # continued on the next line
                i += 1
                command = command.rstrip()[:-1] + " " + lines[i]
            i += 1
            for found in re.finditer(r"(?<![\w-])(?:az|Invoke-Az)\s+(.*)", command):
                words = found[1].split()
                name = " ".join(itertools.takewhile(lambda word: re.fullmatch(r"[a-z][a-z-]*", word), words))
                rest = re.split(r"[)|;]", found[1])[0]
                options = set(re.findall(r"(?<!\S)(--?[a-z][a-z-]*)", rest))
                if name and " " in name:  # a command with its group, not a word in a sentence ("az login")
                    _, _, known, _ = used[side].get(name, ("", 0, set(), ""))
                    used[side][name] = (rel, start + 1, known | options, command.strip())
    hits = []
    for name in sorted(used["workflow"].keys() & used["scripts"].keys()):
        (workflow, _, ours, _), (script, line, theirs, text_) = used["workflow"][name], used["scripts"][name]
        if ours != theirs:
            apart = []
            if ours - theirs:
                apart.append(f"{workflow.rsplit('/', 1)[-1]} alone passes {', '.join(sorted(ours - theirs))}")
            if theirs - ours:
                apart.append(f"the scripts alone pass {', '.join(sorted(theirs - ours))}")
            hits.append(Hit(script, line, "deploy-twins", "-", digest(text_), f"az {name}: {'; '.join(apart)}"))
    return hits


def check_ruff(modules: dict[str, Module]) -> list[Hit] | None:
    ruff = shutil.which("ruff")
    if not ruff:
        return None
    done = subprocess.run([ruff, "check", "--isolated", "--no-cache", "--target-version", RUFF_TARGET, "--select",
                           RUFF_RULES, "--output-format", "json", "--exclude", ",".join(SKIP_DIRS), "."],
                          cwd=SERVER, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if done.returncode not in (0, 1):  # 1 is "found something"; anything else is ruff failing
        print(f"== ruff failed, skipped: {(done.stderr.strip().splitlines() or ['no output'])[-1][:160]}")
        return []
    hits = []
    for found in json.loads(done.stdout or "[]"):
        rel = Path(found["filename"]).resolve().relative_to(SERVER).as_posix()
        if found.get("code") and rel in modules:
            line = found["location"]["row"]
            hits.append(modules[rel].hit(line, "ruff", f"{found['code']} {found['message']}"))
    return hits


# ----------------------------------------------------------------------------------------------------- allowlist

def judged_key(path: str, kind: str, scope: str, code: str) -> tuple[str, ...]:
    """A hit inside a function is judged with its function; one outside any is judged line by line."""
    return (path, kind, scope) if scope not in {"<module>", "-"} else (path, kind, scope, code)


def read_reviewed() -> dict[tuple[str, ...], tuple[str, str]]:
    """judged_key: (hash, why) for each hit judged fine."""
    judged = {}
    if REVIEWED.exists():
        for line in REVIEWED.read_text(encoding="utf-8").splitlines():
            if line.strip() and not line.startswith("#"):
                if len(line.split(None, 3)) < 3:
                    print(f"== reviewed.txt: not <path> <check> <scope>@<hash>, ignored: {line[:100]}")
                    continue
                path, kind, where, *why = line.split(None, 3)
                path, where = re.sub(r":\d+$", "", path), where.rstrip(":")  # as printed: path:line scope@hash:
                scope, _, code = where.rpartition("@")
                judged[judged_key(path, kind, scope, code)] = (code, why[0] if why else "")
    return judged


def static(only: str | None) -> None:
    modules = python_modules()
    by_rel = {m.rel: m for m in modules}
    blockers = blocking_functions(modules)
    committers = {name.split(".")[-1] for m in modules if m.rel.startswith("services/")
                  for _, _, name, f in m.functions if any(method(c) and method(c)[1] == "commit" for c in calls(f))}
    values = config_values(modules)
    hits: list[Hit] = []
    for m in modules:
        hits += check_async_blocking(m, blockers) + check_function_shapes(m, committers) + check_unbounded_read(m)
        hits += check_growing_state(m) + check_module_state(m, values) + check_calls(m) + check_layering(m)
    hits += check_client() + check_deploy_twins()
    ruff = check_ruff(by_rel)
    hits += ruff or []
    hits = [Hit(h.path if h.path.startswith(("client/", "deploy/")) else f"server/{h.path}", *h[1:]) for h in hits]

    judged = read_reviewed()
    used, counts = set(), collections.Counter()
    shown: dict[str, list[str]] = collections.defaultdict(list)
    for h in sorted(set(hits), key=lambda h: (list(KINDS).index(h.kind), h.path, h.line)):
        if only and h.kind != only:
            continue
        counts[h.kind, "hits"] += 1
        key = judged_key(h.path, h.kind, h.scope, h.digest)
        if key in judged:
            used.add(key)
            code, why = judged[key]
            if code == h.digest:
                counts[h.kind, "judged"] += 1
                continue
            shown[h.kind].append(f"{h.path}:{h.line} {h.scope}@{h.digest}: {h.detail}  [changed since judged: {why}]")
        else:
            shown[h.kind].append(f"{h.path}:{h.line} {h.scope}@{h.digest}: {h.detail}")

    for kind in KINDS:
        if counts[kind, "hits"]:
            print(f"== {kind} ({KINDS[kind]}): {counts[kind, 'hits']} hits, {counts[kind, 'judged']} judged fine "
                  f"before, {len(shown[kind])} to judge")
            if shown[kind]:
                print("\n".join(shown[kind]))
    if ruff is None:
        print("== ruff: not installed, skipped (pip install ruff)")
    stale = [k for k in judged if k not in used and (not only or k[1] == only)]
    if stale:
        print(f"== reviewed.txt: {len(stale)} lines match nothing now (code moved or gone): delete them")
        print("\n".join(" ".join(k) for k in stale))
    total = sum(len(v) for v in shown.values())
    print(f"== {total} to judge of {sum(counts[k, 'hits'] for k in KINDS)} hits: "
          + ", ".join(f"{k} {len(shown[k])}/{counts[k, 'hits']}" for k in KINDS if counts[k, "hits"]))


# --------------------------------------------------------------------------------------------------------- tests

def server_python(given: str | None) -> str:
    if given:
        return given
    for candidate in (SERVER / "venv" / "Scripts" / "python.exe", SERVER / "venv" / "bin" / "python"):
        if candidate.exists():
            return str(candidate)
    return sys.executable


def ranges(lines: list[int]) -> str:
    spans, start, prev = [], None, None
    for n in sorted(lines):
        if start is None:
            start = prev = n
        elif n <= prev + 3:  # a gap of a line or two is one place to read
            prev = n
        else:
            spans.append((start, prev))
            start = prev = n
    if start is not None:
        spans.append((start, prev))
    return ", ".join(str(a) if a == b else f"{a}-{b}" for a, b in spans)


def tests(python: str | None) -> None:
    scratch = Path(tempfile.mkdtemp(prefix="codebase-review-"))
    try:
        run_tests(server_python(python), scratch)
    finally:  # also when it stops part way
        shutil.rmtree(scratch, ignore_errors=True)


def run_tests(py: str, scratch: Path) -> None:
    (scratch / "probe").mkdir()
    # Bytecode goes to the temporary folder rather than next to the code, and the import timing below reuses it
    bytecode = {"PYTHONPYCACHEPREFIX": str(scratch / "pycache")}
    env = dict(os.environ, REVIEW_PROBE_DIR=str(scratch / "probe"), COVERAGE_FILE=str(scratch / ".coverage"),
               PYTHONPATH=os.pathsep.join(filter(None, [str(SKILL), os.environ.get("PYTHONPATH")])), **bytecode)
    has_cov = subprocess.run([py, "-c", "import pytest_cov"], capture_output=True).returncode == 0
    command = [py, "-W", "default", "-m", "pytest", "-q", "-p", "probe", "-p", "no:cacheprovider"]
    if has_cov:
        command += [f"--cov={c}" for c in COVERED] + [f"--cov-report=json:{scratch / 'coverage.json'}"]
    run = subprocess.run(command, cwd=SERVER, env=env, capture_output=True, text=True, encoding="utf-8",
                         errors="replace")
    output = run.stdout + run.stderr

    print("== tests")
    print("\n".join(line for line in output.splitlines()
                    if re.search(r"\d+ (passed|failed)|^FAILED|^ERROR", line)) or output[-1500:])

    # Grouped by message: where a ResourceWarning shows is where the object was collected, not where it was made
    warned, where = collections.Counter(), collections.defaultdict(set)
    for found in re.finditer(r"^\s+(\S+?):(\d+): (\w+Warning): (.+)$", output, re.M):
        message = f"{found[3]}: {re.sub(r'0x[0-9a-f]+', '…', found[4])[:100]}"
        warned[message] += 1
        if str(ROOT) in found[1] and "site-packages" not in found[1]:
            where[message].add(f"{Path(found[1]).relative_to(ROOT).as_posix()}:{found[2]}")
    if warned:
        print(f"== warnings: {sum(warned.values())}")
        print("\n".join(f"{n}× {w}" + (f" (in the repository at {', '.join(sorted(where[w])[:3])})" if where[w] else "")
                        for w, n in warned.most_common(8)))

    probe = scratch / "probe"
    stalls = sorted((json.loads(line) for f in probe.glob("stall-*.jsonl") for line in f.read_text(encoding="utf-8").splitlines()),
                    key=lambda s: -s["seconds"])
    print(f"== event loop held over 20 ms: {len(stalls)} times, {sum(s['seconds'] >= 0.2 for s in stalls)} over 200 ms")
    if stalls:
        print("\n".join(f"{s['seconds']:.3f} s {s['test']}" for s in stalls[:10]))

    # By table: the columns filtered on, and the routes that ran it. Pages (GET routes) first: a scan matters when
    # a page load pays it on a table that grows; runs holds at most KEEP_RUNS rows (services/runs.py)
    tables = collections.defaultdict(lambda: {"queries": 0, "columns": set(), "routes": set()})
    for f in probe.glob("scan-*.jsonl"):
        for scan in map(json.loads, f.read_text(encoding="utf-8").splitlines()):
            for table in re.findall(r"SCAN (\w+)", scan["plan"]):
                if table.startswith("sqlite_"):
                    continue
                where = re.split(r"\bWHERE\b", scan["sql"], maxsplit=1, flags=re.I)[-1]
                entry = tables[table]
                entry["queries"] += 1
                entry["columns"] |= set(re.findall(r"\b(\w+)\s*(?:[=<>!]|IN\b|IS\b|LIKE\b|BETWEEN\b)", where, re.I))
                entry["routes"] |= set(scan["routes"])
    pages = lambda entry: sorted(r for r in entry["routes"] if r.startswith("GET "))
    print(f"== tables scanned by queries that filter them: {len(tables)} (queries, columns filtered, pages that "
          f"ran them); judge those that grow")
    for table, entry in sorted(tables.items(), key=lambda kv: (-len(pages(kv[1])), kv[0]))[:20]:
        shown = pages(entry)
        columns = sorted(c for c in entry["columns"] if not c.isdigit() and c.upper() not in {"AND", "OR", "NOT"})
        print(f"{table}: {entry['queries']}, by {', '.join(columns) or '?'}; "
              f"{len(shown)} pages" + (f": {', '.join(shown[:3])}" if shown else ""))

    routes = collections.defaultdict(list)
    for f in probe.glob("routes-*.json"):
        for route, counts in json.loads(f.read_text(encoding="utf-8")).items():
            routes[route] += counts
    # Pages are what a query per row slows down: GET routes
    heavy = sorted(((max(c), min(c), len(c), r) for r, c in routes.items()
                    if max(c) >= 20 or max(c) >= 2 * min(c) + 6), reverse=True)
    gets = [h for h in heavy if h[3].startswith("GET ")]
    print(f"== queries per request: {len(routes)} routes called; {len(gets)} GET routes make 20+ or more as the "
          f"data grows (max, min, requests); {len(heavy) - len(gets)} other routes do too")
    if gets:
        print("\n".join(f"{hi:4} {lo:4} {n:4}  {route}" for hi, lo, n, route in gets[:15]))

    if has_cov and not (scratch / "coverage.json").exists():
        print("== coverage: no report (the tests stopped before writing it; see their output above)")
    elif has_cov:
        report = json.loads((scratch / "coverage.json").read_text(encoding="utf-8"))
        report["files"] = {Path(k).as_posix(): v for k, v in report["files"].items()}  # `\` on Windows
        print(f"== coverage {report['totals']['percent_covered']:.0f}%, "
              f"{report['totals']['missing_lines']} lines never run; untested lines in posting, the schedule, the "
              f"record of sweeps and sign-in:")
        for rel in RISKY:
            missing = report["files"].get(rel, {}).get("missing_lines", [])
            if missing:
                print(f"server/{rel} ({len(missing)}): {ranges(missing)}")
    else:
        print("== coverage: skipped (pip install pytest-cov into the server's environment)")

    # Timed with its bytecode compiled, as the server starts every time but the first after an install: timed
    # without it, compiling each module from source is most of what's measured (three times the import, here)
    quiet = dict(os.environ, **bytecode, **QUIET_ENV, **{DATA_ENV: str(scratch / "data")})
    timing = [py, "-X", "importtime", "-c", "import main"]
    subprocess.run(timing, cwd=SERVER, env=quiet, capture_output=True)
    timed = subprocess.run(timing, cwd=SERVER, env=quiet, capture_output=True, text=True, encoding="utf-8",
                           errors="replace")
    own = {p.stem for p in SERVER.iterdir() if p.suffix == ".py" or (p.is_dir() and not p.name.startswith("."))}
    top, total = [], 0.0
    for line in timed.stderr.splitlines():
        found = re.match(r"import time:\s+\d+ \|\s+(\d+) \| ( *)(\S+)$", line)
        if found and found[3] == "main" and not found[2]:
            total = int(found[1]) / 1000
        elif found and "." not in found[3] and found[3] not in own and not found[3].startswith("_") \
                and found[3] != "site":
            top.append((int(found[1]) / 1000, found[3]))  # a package, timed with everything it imports
    if total:
        print(f"== server start imports {total:.0f} ms; slowest packages (tests/test_startup.py lists what mustn't "
              f"load):")
        print("\n".join(f"{t:6.0f} ms {name}" for t, name in sorted(top, reverse=True)[:8]))
    else:
        print(f"== import times: skipped ({(timed.stderr.strip().splitlines() or ['no output'])[-1][:120]})")


# ------------------------------------------------------------------------------------------------------- changes

def git(*args: str) -> str:
    return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True, encoding="utf-8").stdout


@functools.cache
def touched(sha: str) -> dict[str, int]:
    """path: lines added and removed, for the files a commit changed (none for a merge's own)."""
    lines = {}
    for row in git("show", "--numstat", "--no-renames", "--format=", sha).splitlines():
        added, removed, path = (row.split("\t") + ["", ""])[:3]
        if added.isdigit():
            lines[path] = int(added) + int(removed)
    return lines


def tokens(size: int) -> str:
    """Bytes as a rough count of tokens (4 bytes each), which a small area doesn't round to nothing."""
    return f"~{size / 4000:.1f}k" if size < 40_000 else f"~{size // 4000}k"


def known(commit: str) -> bool:
    return subprocess.run(["git", "cat-file", "-e", f"{commit}^{{commit}}"], cwd=ROOT, capture_output=True).returncode == 0


def read_ledger() -> tuple[str | None, list[str], list[dict]]:
    last, sweeps, areas = None, [], []
    for line in LEDGER.read_text(encoding="utf-8").splitlines():
        if found := re.match(r"Last review: `?([0-9a-f]{7,40})", line):
            last = found[1]
        if line.startswith("Mechanical sweeps:"):
            sweeps = re.findall(r"\b[0-9a-f]{7,40}\b", line)
        cells = [c.strip().strip("`") for c in line.strip().strip("|").split("|")]
        if line.startswith("|") and len(cells) >= 4 and cells[0] not in {"Area", ""} and not set(cells[0]) <= set("-"):
            areas.append({"name": cells[0], "paths": cells[1].replace("`", "").split(),
                          "commit": cells[2] if re.fullmatch(r"[0-9a-f]{7,40}", cells[2]) else None,
                          "date": cells[3]})
    return last, sweeps, areas


def area_of(path: str, areas: list[dict]) -> str | None:
    for area in areas:
        for spec in area["paths"]:
            if path == spec or (spec.endswith("/") and path.startswith(spec)) or fnmatch.fnmatch(path, spec):
                return area["name"]
    return None


def changes() -> None:
    target = "origin/develop" if git("rev-parse", "--verify", "-q", "origin/develop").strip() else "HEAD"
    last, listed, areas = read_ledger()
    print(f"== against {target} ({git('rev-parse', '--short', target).strip()}); last review: {last or 'not recorded'}")
    sizes = {}  # path: bytes, from `git ls-tree -l`: "<mode> blob <sha> <size>\t<path>"
    for row in git("ls-tree", "-r", "-l", target).splitlines():
        meta, _, path = row.partition("\t")
        if not NOT_REVIEWED.search(path) and meta.split()[-1].isdigit():
            sizes[path] = int(meta.split()[-1])
    sweeps = []
    for area in areas:
        if not area["commit"]:
            files = [p for p in sizes if area_of(p, areas) == area["name"]]
            print(f"== {area['name']}: not read closely yet ({len(files)} files, "
                  f"{tokens(sum(sizes[p] for p in files))} tokens in full)")
            continue
        if not known(area["commit"]):
            print(f"== {area['name']}: commit {area['commit']} not found (a shallow clone? git fetch --unshallow)")
            continue
        changed = collections.Counter()
        for sha in git("rev-list", "--first-parent", f"{area['commit']}..{target}").split():
            message = git("log", "-1", "--format=%B", sha)
            if MECHANICAL.search(message) or any(sha.startswith(s) for s in listed):
                sweeps.append(f"{sha[:7]} {message.splitlines()[0]}")
                continue
            for path, lines in touched(sha).items():
                if not NOT_REVIEWED.search(path) and area_of(path, areas) == area["name"]:
                    changed[path] += lines
        live = {p: n for p, n in changed.items() if git("cat-file", "-t", f"{target}:{p}").strip()}
        if not live:
            print(f"== {area['name']}: read at {area['commit']} ({area['date']}); unchanged since")
            continue
        print(f"== {area['name']}: read at {area['commit']} ({area['date']}); {len(live)} files changed since, "
              f"{sum(live.values())} lines: read their diffs (git diff -U10 {area['commit']} {target} -- <file>)")
        print("\n".join(f"{n:6} {p}" for p, n in sorted(live.items(), key=lambda kv: -kv[1])[:20]))
    if sweeps:
        print("== left out as mechanical sweeps:\n" + "\n".join(sorted(set(sweeps))))
    if last and not known(last):
        print(f"== last review {last} not found (a shallow clone? git fetch --unshallow)")
        last = None
    # Every change to reviewed code, not only those titled as fixes: "Only accept list items whose number starts the
    # line" was one. Bumps, mechanical sweeps and changes to tests, docs or this skill alone are left out
    since = [f"{last}..{target}"] if last else ["--since=30 days ago", target]
    commits = []
    for line in git("log", "--first-parent", "--format=%H %ad %s", "--date=short", *since).splitlines():
        sha, date, subject = line.split(" ", 2)
        reviewed = [p for p in touched(sha) if not NOT_REVIEWED.search(p) and area_of(p, areas)]
        if reviewed and not subject.startswith("Bump ") and not any(sha.startswith(s) for s in listed) \
                and not MECHANICAL.search(git("log", "-1", "--format=%B", sha)):
            files = f"{len(reviewed)} file{'s' * (len(reviewed) != 1)}"
            commits.append(f"{'*' if FIX.search(subject) else ' '} {sha[:7]} {date} {subject} ({files})")
    print(f"== changes to reviewed code since {'the last review' if last else '30 days ago'}: {len(commits)}, * where "
          f"the title reads as a fix. Judge every title; for each fix, look for the same pattern elsewhere "
          f"(git show --stat <sha>, then the fix's own lines)")
    if commits:
        print("\n".join(commits))
    recorded = sorted((a for a in areas if a["commit"]), key=lambda a: a["date"])
    if recorded:
        print("== read longest ago: " + ", ".join(f"{a['name']} ({a['date']})" for a in recorded[:2]))


# -------------------------------------------------------------------------------------------------------- clones

def clones() -> None:
    """Blocks of 8 or more meaningful lines found word for word in two files. Only what must change together counts."""
    width = 8
    files = [p for p in [*SERVER.rglob("*.py"), *CLIENT.rglob("*.ts"), *CLIENT.rglob("*.tsx")]
             if not SKIP_DIRS & set(p.relative_to(ROOT).parts) and ".test." not in p.name]
    seen = collections.defaultdict(list)
    for path in files:
        kept = []
        for number, line in enumerate(path.read_text(encoding="utf-8", errors="ignore").splitlines(), 1):
            line = " ".join(line.split())
            if len(line) >= 12 and not line.startswith(("#", "//", "import ", "from ", "}", ")", "]")):
                kept.append((number, line))
        for i in range(len(kept) - width + 1):
            seen["\n".join(line for _, line in kept[i:i + width])].append((path.relative_to(ROOT).as_posix(),
                                                                           kept[i][0]))
    groups, used = [], set()
    for places in seen.values():
        if len({p for p, _ in places}) < 2 or any(place in used for place in places):
            continue
        groups.append(places)
        used.update((p, n + d) for p, n in places for d in range(-width, width + 1))
    print(f"== {len(groups)} blocks of {width}+ lines in more than one file")
    print("\n".join(" | ".join(f"{p}:{n}" for p, n in g[:3]) for g in groups[:25]))


if __name__ == "__main__":
    if not SERVER.is_dir():
        sys.exit(f"{SERVER} isn't a folder: run the sweep.py at .claude/skills/codebase-review/ of the checkout to review")
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("what", nargs="?", default="static", choices=["static", "tests", "changes", "clones"])
    parser.add_argument("--only", choices=list(KINDS), help="static: one check")
    parser.add_argument("--python", help="tests: the server's Python (default: server/venv's, else this one)")
    arguments = parser.parse_args()
    {"static": lambda: static(arguments.only), "tests": lambda: tests(arguments.python),
     "changes": changes, "clones": clones}[arguments.what]()
