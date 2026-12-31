from pydantic import BaseModel


class Visits(BaseModel):
    # Each number here and below is None until the days kept cover the period (and, for a change, the one before)
    total: int | None = None
    # Against as many days before
    change: int | None = None
    # Of each day's, not over the whole period: Reddit doesn't say who came back another day
    average_unique_visitors: int | None = None


class Members(BaseModel):
    # As of the latest sweep
    total: int | None = None
    # Over the period: those who joined less those who left
    change: int | None = None
    joined: int | None = None
    left: int | None = None


class Contributions(BaseModel):
    """The posts, or the comments: those still up a few days after, and those taken down."""

    total: int | None = None
    change: int | None = None
    removed: int | None = None


class InsightsPeriod(BaseModel):
    # Its length, in full days (UTC)
    days: int
    visits: Visits
    members: Members
    posts: Contributions
    comments: Contributions


class Insights(BaseModel):
    # Shortest first
    periods: list[InsightsPeriod]
    # When a sweep last read the subreddit; None before any did
    checked_at: str | None = None
