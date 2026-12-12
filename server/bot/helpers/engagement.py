"""How the subreddit takes to each site's posts, and the order a sweep searches the sites in because of it.

Each site gets a share of the turns that grows with the upvotes and comments its posts earn, and keeps at least
``min_site_share``. A sweep searches first the site furthest behind its share of the latest posts, so the sites people
engage with post more often, and the others are still tried. With no engagement to go by every share is equal, and
the sites simply take turns. It only counts: the controller and the dashboard (services/engagement.py) give it the
posts, newest first.
"""
from collections import Counter
from datetime import datetime, timedelta

from bot.config import engagement_prior_posts, engagement_settled_hours, min_site_share, site_turns_window
from bot.helpers.post import RedditPost


def upvotes(score: int) -> int:
    """The upvotes a post earned, as Reddit shows them: its score (upvotes less downvotes), less the bot's own."""
    return max(score - 1, 0)


def engagement(post: RedditPost) -> int:
    return upvotes(post.score) + post.comments


def is_settled(post: RedditPost, now: datetime) -> bool:
    """Old enough that its engagement says how it did, rather than that it's new."""
    return now - post.posted_at >= timedelta(hours=engagement_settled_hours)


def site_averages(sites: list[str], posts: list[RedditPost], now: datetime) -> dict[str, float]:
    """Each site's average engagement over its settled posts, pulled towards the average of all of them by
    ``engagement_prior_posts``: a site with no settled posts gets the overall average (with no pull too)."""
    settled = [post for post in posts if post.site in sites and is_settled(post, now)]
    overall = sum(map(engagement, settled)) / len(settled) if settled else 0.0
    averages = {}
    for site in sites:
        its = [engagement(post) for post in settled if post.site == site]
        weight = len(its) + engagement_prior_posts
        averages[site] = (sum(its) + engagement_prior_posts * overall) / weight if weight else overall
    return averages


def site_shares(sites: list[str], posts: list[RedditPost], now: datetime) -> dict[str, float]:
    """Each site's share of the turns, adding up to 1: one more than its average engagement, against the others'.
    Each keeps ``min_site_share`` (or an equal share, with too many sites for that)."""
    if not sites:
        return {}
    weights = {site: 1 + average for site, average in site_averages(sites, posts, now).items()}
    total = sum(weights.values())
    floor = min(min_site_share, 1 / len(sites))
    return {site: floor + (1 - floor * len(sites)) * weight / total for site, weight in weights.items()}


def order_sites(sites: list[str], posts: list[RedditPost], now: datetime) -> list[str]:
    """The sites in the order to search them: the furthest behind its share of the latest ``site_turns_window``
    posts first, then the one that posted least recently, then as ``sites`` lists them."""
    shares = site_shares(sites, posts, now)
    posted = [post.site for post in posts if post.site in shares]
    turns = Counter(posted[:site_turns_window])
    latest = {}  # how many of the sites' posts are newer than each site's newest
    for age, site in enumerate(posted):
        latest.setdefault(site, age)
    return sorted(sites, key=lambda site: (turns[site] / shares[site], -latest.get(site, len(posted))))
