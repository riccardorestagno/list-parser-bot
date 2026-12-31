"""What Reddit says of one day of the subreddit, as bot/helpers/reddit.py reads it and services/insights.py keeps it."""
from dataclasses import dataclass


@dataclass
class DayActivity:
    """One day (UTC, as Reddit counts them) of the subreddit. A number is None when Reddit didn't give it."""

    visits: int | None = None
    unique_visitors: int | None = None
    # New members; Reddit doesn't say how many left
    joined: int | None = None
    # How many there were when last read that day: Reddit only gives today's
    members: int | None = None
    posts: int | None = None
    posts_removed: int | None = None
    comments: int | None = None
    comments_removed: int | None = None
