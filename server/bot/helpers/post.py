from dataclasses import dataclass
from datetime import datetime


@dataclass(frozen=True)
class Article:
    """An article as a site's archive lists it."""

    title: str
    link: str


class AlreadyPosted(Exception):
    """The article was posted before, though the subreddit's posts no longer show it (a post deleted or taken down)."""


@dataclass(frozen=True)
class Post:
    """A list article a sweep found, and the Reddit post made of it (None when the sweep only looked)."""

    site: str
    title: str
    article_url: str
    reddit_url: str | None = None


@dataclass(frozen=True)
class SiteSearch:
    """One site a sweep searched, by its name as the post's flair, and the error that stopped it, if one did."""

    site: str
    error: Exception | None = None


@dataclass(frozen=True)
class RedditPost:
    """One of the subreddit's posts as a sweep reads it: its site by its flair (None without one), and the
    engagement it had then. ``score`` is upvotes less downvotes, the bot's own upvote included."""

    reddit_id: str
    site: str | None
    title: str
    reddit_url: str
    posted_at: datetime
    score: int
    comments: int
