"""Creates feature/<name> from the latest origin/develop and brings the uncommitted work along.

    python new_branch.py <name> --repo <checkout>

Everything that could stop it is checked first, so a refusal (exit code 1) leaves the checkout as it was. The work
moves through a stash entry found by its own commit, never by its place on top: every worktree of the repository
shares the stash, and another session may push or pop at the same time. The new branch's upstream is its own
origin/feature/<name>, so a plain `git push` never aims at develop. Nothing is committed or pushed.

Any Python 3.12+, no packages, git 2.40+; on Windows as on Linux.
"""
import argparse
import re
import subprocess
import sys
import uuid
from pathlib import Path
from typing import NoReturn

BASE = "develop"
SHARED = {"develop", "main"}  # nobody's own branch: their commits aren't work that would be left behind
NAME = re.compile(r"[a-z0-9]+(-[a-z0-9]+)*")
LONGEST = 40
IN_PROGRESS = ("MERGE_HEAD", "CHERRY_PICK_HEAD", "REVERT_HEAD", "rebase-merge", "rebase-apply")


class Checkout:
    def __init__(self, folder: str):
        self.folder = folder

    def run(self, *args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(["git", "-C", self.folder, "-c", "core.quotePath=false", *args],
                              capture_output=True, text=True, encoding="utf-8", errors="replace")

    def ok(self, *args: str) -> bool:
        return self.run(*args).returncode == 0

    def read(self, *args: str) -> str:
        done = self.run(*args)
        if done.returncode:
            sys.exit(f"git {' '.join(args)} failed:\n{said(done)}")
        return done.stdout.rstrip("\n")

    def lines(self, *args: str) -> list[str]:
        return self.read(*args).splitlines()

    def unmerged(self) -> list[str]:
        return self.lines("diff", "--name-only", "--diff-filter=U")

    def changes(self) -> list[str]:
        return self.lines("status", "--porcelain", "--untracked-files=all")

    def counts(self) -> str:
        staged = unstaged = untracked = 0
        for line in self.changes():
            untracked += line.startswith("??")
            staged += line[0] not in " ?"
            unstaged += line[1] not in " ?"
        return f"{staged} staged, {unstaged} unstaged, {untracked} untracked"

    def stash_place(self, commit: str) -> str | None:
        """Where an entry is now (`stash@{n}`): it moves when another session pushes or pops."""
        for line in self.lines("stash", "list", "--format=%H %gd"):
            sha, place = line.split(" ", 1)
            if sha == commit:
                return place
        return None


def said(done: subprocess.CompletedProcess[str]) -> str:
    return (done.stderr.strip() or done.stdout.strip() or "(no output)")[-1500:]


def refuse(why: str) -> NoReturn:
    sys.exit(f"Nothing was changed. {why}")


def listed(names: list[str]) -> str:
    more = [f"  ... {len(names) - 20} more"] if len(names) > 20 else []
    return "\n".join([f"  {name}" for name in names[:20]] + more)


def check_name(repo: Checkout, given: str) -> str:
    name = given.removeprefix("feature/")
    if not NAME.fullmatch(name) or len(name) > LONGEST:
        refuse(f"'{name}' isn't a branch description: lowercase words joined by hyphens, {LONGEST} characters at most.")
    branch = f"feature/{name}"
    if repo.ok("show-ref", "--verify", "--quiet", f"refs/heads/{branch}"):
        refuse(f"{branch} exists already in this repository: pick another name.")
    if repo.ok("ls-remote", "--exit-code", "--heads", "origin", f"refs/heads/{branch}"):
        refuse(f"{branch} exists already on origin: pick another name.")
    return branch


def check_checkout(repo: Checkout) -> None:
    inside = repo.run("rev-parse", "--show-prefix")
    if inside.returncode:
        refuse(f"{repo.folder} isn't a git checkout.")
    if inside.stdout.strip():
        # A worktree under .claude/worktrees/ sits inside the main checkout: one folder too high is another checkout
        refuse(f"{repo.folder} is a folder inside {repo.read('rev-parse', '--show-toplevel')}, not a checkout's own "
               "folder: give --repo the checkout (or worktree) the session works in.")
    for name in IN_PROGRESS:
        if (Path(repo.folder) / repo.read("rev-parse", "--git-path", name)).exists():
            refuse(f"A merge, rebase, revert or cherry-pick is in progress ({name}): finish or abort it first.")
    if unmerged := repo.unmerged():
        refuse("These files have unresolved conflicts:\n" + listed(unmerged))


def latest_base(repo: Checkout) -> tuple[str, list[str]]:
    """What to start from: develop as origin has it now, or the local one when origin can't be reached."""
    remote = f"refs/remotes/origin/{BASE}"
    fetched = repo.run("fetch", "origin", f"+refs/heads/{BASE}:{remote}")
    if fetched.returncode == 0:
        return f"origin/{BASE}", []
    if not repo.ok("show-ref", "--verify", "--quiet", f"refs/heads/{BASE}"):
        refuse(f"origin/{BASE} couldn't be fetched and there's no local {BASE}:\n{said(fetched)}")
    return BASE, [f"origin/{BASE} couldn't be fetched, so this starts from the local {BASE}, which may be old: "
                  f"{said(fetched)}"]


def check_conflicts(repo: Checkout, base: str, allowed: bool) -> None:
    """Tries the uncommitted work on the base without touching a file."""
    there = set(repo.lines("ls-tree", "-r", "--name-only", base))
    if taken := [f for f in repo.lines("ls-files", "--others", "--exclude-standard") if f in there]:
        refuse(f"{base} has files these untracked ones would replace. Compare each with "
               f"`git show {base}:<file>`, then move or delete it:\n" + listed(taken))
    work = repo.read("stash", "create")  # a commit of the tracked changes, on no branch and in no list
    if not work or allowed:
        return
    tried = repo.run("merge-tree", "--write-tree", "--name-only", "--no-messages", f"--merge-base={work}^1", base, work)
    if tried.returncode == 1:
        refuse(f"The uncommitted work conflicts with {base} in:\n" + listed(tried.stdout.splitlines()[1:])
               + "\nAsk the user. --allow-conflicts creates the branch and leaves the conflicts to resolve there.")


def put_back(repo: Checkout, commit: str) -> tuple[str, bool]:
    """Restores the work: what to say about it, and whether all of it is back (the entry can go)."""
    done = repo.run("stash", "apply", "--index", commit)
    if done.returncode == 0:
        return "", True
    if not repo.unmerged() and not repo.changes():
        # What was staged doesn't fit the base as it is: git touched nothing, so the work goes back unstaged
        done = repo.run("stash", "apply", commit)
        if done.returncode == 0:
            return "What was staged came back unstaged: it didn't fit develop's version of those files.", True
    if unmerged := repo.unmerged():
        return "Conflicts to resolve in:\n" + listed(unmerged), False
    return f"The work didn't come back whole:\n{said(done)}", False


def drop(repo: Checkout, commit: str) -> None:
    if place := repo.stash_place(commit):
        repo.run("stash", "drop", place)


def check_push(repo: Checkout, branch: str) -> str:
    """Where a plain `git push` goes, asked of git itself. Sends nothing."""
    ref = f"refs/heads/{branch}"
    tried = repo.run("push", "--dry-run", "--porcelain")
    if f"{ref}:{ref}" in tried.stdout:
        return f"a plain `git push` publishes it to origin/{branch}"
    return f"NOT CHECKED where a plain `git push` goes; it's set to origin/{branch}. git said: {said(tried)}"


def main() -> None:
    sys.stdout.reconfigure(errors="replace")
    sys.stderr.reconfigure(errors="replace")
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("name", help="2 to 5 words on what the change does: polygon-parser-fix")
    parser.add_argument("--repo", required=True, help="absolute path of the checkout or worktree the session works in")
    parser.add_argument("--leave-commits", action="store_true",
                        help="the user agreed that the current branch's own commits stay on it")
    parser.add_argument("--allow-conflicts", action="store_true",
                        help="the user agreed to resolve conflicts on the new branch")
    given = parser.parse_args()

    repo = Checkout(given.repo)
    check_checkout(repo)
    branch = check_name(repo, given.name)
    base, notes = latest_base(repo)
    was = repo.read("branch", "--show-current")
    start = was or repo.read("rev-parse", "HEAD")
    own = repo.lines("log", "--oneline", f"{base}..HEAD") if was not in SHARED else []
    if own and not given.leave_commits:
        refuse(f"{start} has commits {base} doesn't, and only uncommitted work moves:\n" + listed(own)
               + "\nAsk the user whether they stay there. If so, run this again with --leave-commits.")
    check_conflicts(repo, base, given.allow_conflicts)

    before, commit = repo.counts(), None
    if repo.changes():
        label = f"create-feature-branch: carry-over {branch} {uuid.uuid4().hex[:12]}"
        repo.read("stash", "push", "--include-untracked", "-m", label)
        commit = next((line.split(" ", 1)[0] for line in repo.lines("stash", "list", "--format=%H %gs")
                       if line.endswith(label)), None)
        if commit is None:
            sys.exit(f"The uncommitted work was stashed as '{label}' but isn't in `git stash list`: stop and look.")
    switched = repo.run("switch", "--no-track", "-c", branch, base)
    if switched.returncode:
        problem, whole = put_back(repo, commit) if commit else ("", True)
        if commit and whole:
            drop(repo, commit)
        sys.exit(f"The branch wasn't created, and the checkout is still on {start}. git said: {said(switched)}\n"
                 + (problem if whole else f"{problem}\nThe work is safe in stash commit {commit}."))
    repo.read("config", f"branch.{branch}.remote", "origin")
    repo.read("config", f"branch.{branch}.merge", f"refs/heads/{branch}")

    problem, whole = put_back(repo, commit) if commit else ("", True)
    if commit and whole:
        drop(repo, commit)
    print(f"Created {branch} from {base} ({repo.read('rev-parse', '--short', 'HEAD')}); it was on {start}.")
    print(f"Push: {check_push(repo, branch)}.")
    print(f"Uncommitted work: {before} before, {repo.counts()} now.")
    for note in [*notes, problem]:
        if note:
            print(note)
    if not whole:
        print(f"All of it is also safe in stash commit {commit}. Once it's restored, drop that entry and no other: "
              "find its place with `git stash list --format=\"%H %gd\"`.")
        sys.exit(3)


if __name__ == "__main__":
    main()
