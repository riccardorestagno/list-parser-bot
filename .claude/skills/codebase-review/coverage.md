# What each review read closely

`sweep.py changes` reads this file: for each area, what changed on `origin/develop` since the commit it was last read closely at, and for the fixes, since the last review. Update it at the end of every review (SKILL.md, step 6): the commit is `git rev-parse --short origin/develop` at the start of that review, and an area gets it only if it was read closely, not skimmed.

A file belongs to the first area whose paths match it (a folder ends in `/`; `*` matches any characters). Tests, `dev`, data and text files aren't reviewed and belong to none.

Last review: `0d4a33d` (2026-11-22, when this skill was added)

Mechanical sweeps: `98f42e6` (#30). Left out of the diffs, as is every PR whose Notes have a line starting `Mechanical sweep:`.

| Area | Paths | Read closely at | On | Notes |
|---|---|---|---|---|
| Request path | `server/main.py` `server/settings.py` `server/db/session.py` `server/api/auth.py` `server/api/errors.py` `server/services/auth.py` `server/services/errors.py` | — | — | |
| Background work | `server/services/scheduler.py` `server/services/sweep.py` `server/bot/controller.py` | — | — | |
| Outside calls | `server/bot/helpers/` `server/bot/parsers/` `server/bot/config.py` | — | — | |
| Record of sweeps | `server/services/runs.py` `server/services/status.py` `server/db/` | — | — | |
| Other server code | `server/` | — | — | |
| Client core | `client/src/App.tsx` `client/src/main.tsx` `client/src/utils/` | — | — | |
| Client screens | `client/src/` | — | — | |
| CI and deploy | `.github/` `deploy/` | — | — | |
