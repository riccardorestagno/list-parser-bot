from collections import Counter, defaultdict
from collections.abc import Callable, Iterable
from datetime import date, datetime, time, timedelta, UTC
from typing import Any

import praw

from bot.config import post_previously_made_search_limit, subreddit
from bot.helpers.activity import DayActivity
from bot.helpers.devvit import DevvitApp
from bot.helpers.enums import convert_enum_to_string
from bot.helpers.post import RedditPost
from settings import (REDDIT_CLIENT_ID, REDDIT_CLIENT_SECRET, REDDIT_PASSWORD, REDDIT_THROUGH, REDDIT_USER_AGENT,
                      REDDIT_USERNAME)

# The most of anything Reddit lists, 100 a request, the deleted ones it leaves out included. So a listing that ends
# after this many or more may have been cut short; one ending sooner had no more to give
LISTING_LIMIT = 1000
LISTING_CUT_SHORT = 500

# What the moderation log calls taking a post or a comment down, by a moderator, AutoModerator or Reddit's own filters
POST_REMOVALS = ("removelink", "spamlink")
COMMENT_REMOVALS = ("removecomment", "spamcomment")


def connect_to_reddit():
    """What the bot reaches Reddit with: PRAW, or Reddit's app when the settings say so. One of the two,
    and never the other in its place when it fails, or both could post the same list."""

    if REDDIT_THROUGH == "devvit":
        return DevvitApp()
    if REDDIT_THROUGH != "praw":
        raise RuntimeError(f'LISTBOT_REDDIT_THROUGH must be "praw" or "devvit", not "{REDDIT_THROUGH}"')
    if not all((REDDIT_CLIENT_ID, REDDIT_CLIENT_SECRET, REDDIT_USER_AGENT, REDDIT_USERNAME, REDDIT_PASSWORD)):
        raise RuntimeError("The bot's Reddit account isn't set up: it needs LISTBOT_REDDIT_CLIENT_ID, "
                           "_CLIENT_SECRET, _USER_AGENT, _USERNAME and _PASSWORD (server/.env.example)")

    return praw.Reddit(client_id=REDDIT_CLIENT_ID,
                       client_secret=REDDIT_CLIENT_SECRET,
                       user_agent=REDDIT_USER_AGENT,
                       username=REDDIT_USERNAME,
                       password=REDDIT_PASSWORD)


def recent_posts(reddit, limit=post_previously_made_search_limit):
    """The subreddit's newest posts, newest first, in one request."""

    if isinstance(reddit, DevvitApp):
        return reddit.recent_posts(limit)
    return list(reddit.subreddit(subreddit).new(limit=limit))


def read_post(submission) -> RedditPost:
    """A post as the listing gave it: reading these asks Reddit nothing more."""

    return RedditPost(reddit_id=submission.id,
                      site=submission.link_flair_text,
                      title=submission.title,
                      reddit_url=f"https://www.reddit.com{submission.permalink}",
                      posted_at=datetime.fromtimestamp(submission.created_utc, UTC),
                      score=submission.score,
                      comments=submission.num_comments)


def post_to_reddit(headline, main_text, link, website, reddit=None) -> RedditPost:
    """Module that takes the title, main text and link to article and posts directly to Reddit. Returns the post as just
    made: the bot's own upvote and no comments, without asking Reddit again. A sweep passes the connection it already
    has; without one, this signs in."""

    reddit = reddit or connect_to_reddit()

    text = f"{main_text}\n[Link to article]({link})"
    site = convert_enum_to_string(website)
    if isinstance(reddit, DevvitApp):
        submission = reddit.post_list(headline, text, link, site)
    else:
        submission = reddit.subreddit(subreddit).submit(title=headline, selftext=text)
        submission.mod.flair(text=site)

    return RedditPost(reddit_id=submission.id, site=site, title=headline,
                      reddit_url=f"https://www.reddit.com{submission.permalink}", posted_at=datetime.now(UTC),
                      score=1, comments=0)


def utc_day(item) -> date:
    """The day a post or a comment was made, or a moderator acted: in UTC, like Reddit's own days."""

    return datetime.fromtimestamp(item.created_utc, UTC).date()


def items_since(listing, since: date) -> tuple[list[Any], date]:
    """A listing's items (newest first) from ``since`` on, and the first day they're all there from: ``since``, unless
    Reddit cut the listing short before it. Asks for no more pages than that takes."""

    items = []
    for item in listing:
        if utc_day(item) < since:
            return items, since
        items.append(item)
    return items, utc_day(items[-1]) + timedelta(days=1) if len(items) >= LISTING_CUT_SHORT else since


def per_day(days: Iterable[date], first: date, last: date) -> dict[date, int]:
    """How many times each day from ``first`` to ``last`` comes up, 0 included."""

    counts = Counter(days)
    return {day: counts[day] for day in (first + timedelta(days=n) for n in range((last - first).days + 1))}


def published(listing, since: date, last: date) -> dict[date, int]:
    """The posts or comments still up, by the day they were made."""

    items, first = items_since(listing, since)
    # A moderator's listing has the removed ones too. Read from what the listing gave: asking the item itself for
    # something it lacks sends a request for each
    return per_day((utc_day(item) for item in items if not vars(item).get("banned_by")), first, last)


def removed(log: Callable[[str], Iterable[Any]], actions: tuple[str, ...], since: date, last: date) -> dict[date, int]:
    """The posts or comments taken down (``log`` gives the moderation log's entries of one action), by the day they were: one a filter then a moderator removed counts once, on
    the later day."""

    logs = [items_since(log(action), since) for action in actions]
    days = {}
    for entry in (entry for entries, _ in logs for entry in entries):
        days[entry.target_fullname] = max(utc_day(entry), days.get(entry.target_fullname, since))
    return per_day(days.values(), max(first for _, first in logs), last)


def read_traffic(community, last: date) -> dict[date, DayActivity]:
    """The visits and new members of each day Reddit still has (about two months), up to ``last``. Only a moderator
    may see them."""

    days = {datetime.fromtimestamp(start, UTC).date(): DayActivity(visits=visits, unique_visitors=unique, joined=joined)
            for start, unique, visits, joined in community.traffic()["day"]}
    # Reddit counts a day or two late, and lists the days it hasn't counted yet with nobody visiting
    counted = max((day for day, activity in days.items() if activity.unique_visitors), default=date.min)
    return {day: activity for day, activity in days.items() if day <= min(counted, last)}


def or_nothing(what: str, read: Callable[..., dict[date, Any]], *args) -> dict[date, Any]:
    """What a read gives, or nothing when it fails, however it does: the account may not see it, Reddit no longer has
    it or is having a moment. The other reads don't wait on it."""

    try:
        return read(*args)
    except Exception as error:
        print(f"Couldn't read the subreddit's {what}: {type(error).__name__}: {error}")
        return {}


def read_activity(since: date, reddit=None) -> dict[date, DayActivity]:
    """The subreddit day by day: its visits, posts and comments from ``since`` to yesterday, the last full day, and
    its members today."""

    reddit = reddit or connect_to_reddit()
    if isinstance(reddit, DevvitApp):
        return read_activity_through_app(since, reddit)
    community = reddit.subreddit(subreddit)
    today = datetime.now(UTC).date()
    last = today - timedelta(days=1)
    # First, and not let off: when even this fails, Reddit is out of reach and there's nothing to keep
    members = community.subscribers

    days = defaultdict(DayActivity, or_nothing("traffic", read_traffic, community, last))
    days[today].members = members
    def log(action):
        return community.mod.log(action=action, limit=LISTING_LIMIT)

    add_counts(days, {
        "posts": or_nothing("posts", published, community.new(limit=LISTING_LIMIT), since, last),
        "posts_removed": or_nothing("removed posts", removed, log, POST_REMOVALS, since, last),
        "comments": or_nothing("comments", published, community.comments(limit=LISTING_LIMIT), since, last),
        "comments_removed": or_nothing("removed comments", removed, log, COMMENT_REMOVALS, since, last),
    })
    return dict(days)


def add_counts(days: defaultdict[date, DayActivity], counts: dict[str, dict[date, int]]) -> None:
    """Puts each number's count of each day in that day."""

    for number, by_day in counts.items():
        for day, count in by_day.items():
            setattr(days[day], number, count)


def comments_counted(app: DevvitApp, start: float, since: date, last: date) -> dict[date, int]:
    """The comments still up, by the day they were made, from the first full day the app counted them."""

    comments, counted_from = app.comments_since(start)
    first = max(since, datetime.fromtimestamp(counted_from, UTC).date() + timedelta(days=1))
    return per_day((utc_day(comment) for comment in comments), first, last)


def read_activity_through_app(since: date, app: DevvitApp) -> dict[date, DayActivity]:
    """read_activity, by Reddit's app: without the visits and who joined, which Reddit doesn't give an app."""

    today = datetime.now(UTC).date()
    last = today - timedelta(days=1)
    start = datetime.combine(since, time.min, UTC).timestamp()
    days = defaultdict(DayActivity)
    days[today].members = app.members()  # not let off, as in read_activity

    def log(action):
        return app.removals_since(action, start)

    add_counts(days, {
        "posts": or_nothing("posts", published, app.posts_since(start), since, last),
        "posts_removed": or_nothing("removed posts", removed, log, POST_REMOVALS, since, last),
        "comments": or_nothing("comments", comments_counted, app, start, since, last),
        "comments_removed": or_nothing("removed comments", removed, log, COMMENT_REMOVALS, since, last),
    })
    return dict(days)


def send_error_message(stack_trace):
    """If a runtime error has occurred, PM a mod with the error details. Reddit's app writes to the subreddit's modmail
    instead, as Devvit asks of a message to a moderator."""
    reddit = connect_to_reddit()

    if isinstance(reddit, DevvitApp):
        reddit.notify(f'ERROR - r/{subreddit}', stack_trace)
    else:
        reddit.redditor('Improbably_wrong').message(f'ERROR - r/{subreddit}', stack_trace)
