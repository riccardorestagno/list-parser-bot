# Already decided: not findings

Step 4 of `SKILL.md`. Report one of these only if something new changes the decision, and say what. A sweep hit a decision covers goes in `reviewed.txt` with the decision as its reason. An entry that starts *Left for later* is a bug put off, not a decision that it's fine: name it in one line of the report until it's fixed.

- **A title's list count can be a year**: `get_article_list_count` takes the first number in the title, so "Best 2024 Albums: 10 Picks" counts 2024 and the article is skipped. The user chose to leave it: skipping an article is safe, and such titles are rare.
- **Cracked's parser reads each link's `title` attribute directly**, so a card without one would fail that sweep. The user chose to leave it: Cracked's cards carry it, and a page that changed is a parser fix when it happens (CLAUDE.md).
- **The insights count days in UTC, not in anyone's own time**: Reddit counts a subreddit's traffic by UTC days, so the posts, comments, removals and members kept beside it (`services/insights.py`, `bot/helpers/reddit.py`) are cut the same way. By design: a local day would add up different hours than the visits.
