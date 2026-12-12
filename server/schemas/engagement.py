from pydantic import BaseModel


class SiteEngagement(BaseModel):
    site: str
    # Its share of the turns, 0 to 1: how often it's searched first, against the others
    share: float
    # Among the subreddit's latest posts, as many as a sweep reads
    posts: int
    # Those old enough to count towards its averages (and its share)
    settled_posts: int
    # Over the settled posts; None without any
    average_upvotes: float | None = None
    average_comments: float | None = None


class PostEngagement(BaseModel):
    site: str
    title: str
    reddit_url: str
    posted_at: str
    # Less the bot's own
    upvotes: int
    comments: int


class Engagement(BaseModel):
    # In the order the next sweep searches them
    sites: list[SiteEngagement]
    # The posts that earned the most, best first: those that earned nothing aren't listed
    top_posts: list[PostEngagement]
    # When a sweep last read the posts; None before any did
    checked_at: str | None = None
    settled_hours: int
