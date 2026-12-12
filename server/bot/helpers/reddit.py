from datetime import datetime, UTC

import praw

from bot.config import post_previously_made_search_limit, subreddit
from bot.helpers.enums import convert_enum_to_string
from bot.helpers.post import RedditPost
from settings import REDDIT_CLIENT_ID, REDDIT_CLIENT_SECRET, REDDIT_PASSWORD, REDDIT_USER_AGENT, REDDIT_USERNAME


def connect_to_reddit():
    """Connects the bot to the Reddit client."""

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

    submission = reddit.subreddit(subreddit).submit(title=headline, selftext=f"{main_text}\n[Link to article]({link})")
    site = convert_enum_to_string(website)
    submission.mod.flair(text=site)

    return RedditPost(reddit_id=submission.id, site=site, title=headline,
                      reddit_url=f"https://www.reddit.com{submission.permalink}", posted_at=datetime.now(UTC),
                      score=1, comments=0)


def send_error_message(stack_trace):
    """If a runtime error has occurred, PM a mod with the error details."""
    reddit = connect_to_reddit()

    reddit.redditor('Improbably_wrong').message(f'ERROR - r/{subreddit}', stack_trace)
