"""The engagement of the bot's posts: what each sweep read of the subreddit's latest posts, kept so the dashboard shows
how each site and post does, and the share of the turns each site gets for it (bot/helpers/engagement.py).

``services/sweep.py`` records the posts after each sweep; the newest KEEP_POSTS are kept.
"""
from datetime import datetime
from typing import Any

from bot.config import active_sites, engagement_settled_hours, post_previously_made_search_limit
from bot.helpers.engagement import engagement, is_settled, order_sites, site_shares, upvotes
from bot.helpers.enums import ArticleType, convert_enum_to_string
from bot.helpers.post import RedditPost
from db.session import connect
from services.runs import timestamp, utc_now

# About two months of posts at one every 90 minutes; scores of posts past a sweep's reach stay as last read
KEEP_POSTS = 1000
TOP_POSTS = 10

# Every site's flair, those switched off too: their posts are the bot's all the same
SITE_FLAIRS = {convert_enum_to_string(site) for site in ArticleType if site != ArticleType.All}


def record_posts(posts: list[RedditPost], checked_at: datetime | None = None) -> None:
    """Keep what a sweep read of each of the bot's posts (the others, without a site's flair, are left out), over what
    an earlier sweep read, and let the oldest go."""
    checked = timestamp(checked_at or utc_now())
    rows = [(post.reddit_id, post.site, post.title, post.reddit_url, timestamp(post.posted_at), post.score,
             post.comments, checked) for post in posts if post.site in SITE_FLAIRS]
    if not rows:
        return
    conn = connect()
    try:
        conn.executemany(
            """
            INSERT INTO posts (reddit_id, site, title, reddit_url, posted_at, score, comments, checked_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT (reddit_id) DO UPDATE SET site = excluded.site, title = excluded.title,
                score = excluded.score, comments = excluded.comments, checked_at = excluded.checked_at
            """,
            rows,
        )
        conn.execute("DELETE FROM posts WHERE reddit_id NOT IN"
                     " (SELECT reddit_id FROM posts ORDER BY posted_at DESC LIMIT ?)", (KEEP_POSTS,))
        conn.commit()
    finally:
        conn.close()


def latest_posts(limit: int) -> tuple[list[RedditPost], str | None]:
    """The posts the latest sweep read, newest first, and when it read them (None before any sweep did): the same the
    sweep ranked the sites by, without those deleted or pushed out of the subreddit's newest since."""
    conn = connect()
    try:
        checked = conn.execute("SELECT MAX(checked_at) AS checked_at FROM posts").fetchone()["checked_at"]
        rows = conn.execute("SELECT * FROM posts WHERE checked_at = ? ORDER BY posted_at DESC LIMIT ?",
                            (checked, limit)).fetchall()
    finally:
        conn.close()
    posts = [RedditPost(reddit_id=row["reddit_id"], site=row["site"], title=row["title"], reddit_url=row["reddit_url"],
                        posted_at=datetime.fromisoformat(row["posted_at"]), score=row["score"],
                        comments=row["comments"]) for row in rows]
    return posts, checked


def average(values: list[int]) -> float | None:
    return sum(values) / len(values) if values else None


def engagement_summary(now: datetime | None = None) -> dict[str, Any]:
    """How each site switched on does, in the order the next sweep searches them, and the posts that did best.

    Read from the bot's posts among those the latest sweep read, so the shares are those the bot goes by; the
    averages count only the settled posts, as the shares do.
    """
    now = now or utc_now()
    sites = active_sites()
    posts, checked_at = latest_posts(post_previously_made_search_limit)
    shares = site_shares(sites, posts, now)

    summaries = []
    for site in order_sites(sites, posts, now):
        its = [post for post in posts if post.site == site]
        settled = [post for post in its if is_settled(post, now)]
        summaries.append({
            "site": site,
            "share": shares[site],
            "posts": len(its),
            "settled_posts": len(settled),
            "average_upvotes": average([upvotes(post.score) for post in settled]),
            "average_comments": average([post.comments for post in settled]),
        })

    top = sorted(posts, key=engagement, reverse=True)[:TOP_POSTS]
    return {
        "sites": summaries,
        "top_posts": [{"site": post.site, "title": post.title, "reddit_url": post.reddit_url,
                       "posted_at": timestamp(post.posted_at), "upvotes": upvotes(post.score),
                       "comments": post.comments} for post in top if engagement(post) > 0],
        "checked_at": checked_at,
        "settled_hours": engagement_settled_hours,
    }
