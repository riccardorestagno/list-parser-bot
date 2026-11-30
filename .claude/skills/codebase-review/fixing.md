# Fixing what a codebase review found

Step 7 of `SKILL.md`, read once the user has said which findings to fix.

## Branches

**Group the fixes into branches so that no two branches touch the same file**, tests included. Fixes that share a file go together; small unrelated ones can share one branch. Independent branches merge in any order and are reviewed one at a time. Typical groups here: the scheduler and sweep, the parsers, the record of runs, the client. `coverage.md` and `reviewed.txt` (step 6) go in the first branch, unless they already went in a PR of their own.

For each branch:
1. Create it as the `create-feature-branch` skill does: `git switch --no-track -c feature/<desc> origin/develop`, then the two `git config` lines.
2. List every file the group needs, read them in one pass, make the edits, then run the tests once (`CLAUDE.md`'s *Working style*).
3. Follow the conventions that apply: a new column is an `ALTER` in `run_migrations` (`db/migrations.py`) with a default that suits the rows already there; a unique index on rows that weren't always unique first removes the doubles there, or the server won't start; a parser fix keeps its article links exactly as they were. Bring what you touch in line with *Layering*.
4. Add or extend a test for each fix that fails without it. Merging duplicates changes no behaviour: the tests that covered each copy must still pass untouched, and that is its test.
5. Keep the skill current in the same branch (`SKILL.md`'s *Keeping this skill current*, which `CLAUDE.md` asks for): a fix of a new kind of problem adds its line to step 3 and, when code can find it, a check in `sweep.py`, run with `--only <check>` on the code from before the fix; a finding the user declined goes in step 4, with its sweep hits in `reviewed.txt`.
6. Run what CI runs for what changed: `python -m pytest -q` for the server; `npx tsc --noEmit`, `yarn test --run` and `yarn build` for the client.
7. For a branch that changes migrations, background work, posting, sign-in or access: have a sub-agent on a cheap model, given only the diff and one paragraph of intent, look for real bugs. Judge each thing it reports against the code before acting on it.
8. Commit, push, and open the PR into `develop` with a title and description written as `done-message` writes them. No attribution lines. List under `### Notes` anything that changes behaviour, deletes data or runs at startup, and what moved between layers.

Don't offer to watch the PRs.

## Close

- A table of the PRs: number, branch, what each fixes.
- What changes behaviour, in one list the user reads before merging.
- What wasn't done, and why.
- Any correction to the report: a finding that turned out wrong while fixing it is said plainly.
