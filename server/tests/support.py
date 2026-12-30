"""Helpers shared by the tests (``conftest.py`` sets up the app): tokens like the tools dashboard signs,
with a key made for the tests, and a Reddit the tests make."""
from datetime import date, datetime, time, timedelta, UTC
from types import SimpleNamespace

import jwt
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

ISSUER = "riccardorestagno.com/tools"

_KEY = Ed25519PrivateKey.generate()
PUBLIC_KEY_PEM = _KEY.public_key().public_bytes(
    serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo).decode("ascii")


def make_token(audience=("tools-dashboard", "list-parser-bot"), issuer: str = ISSUER,
               expires_in: timedelta = timedelta(hours=1), key: Ed25519PrivateKey = _KEY) -> str:
    now = datetime.now(UTC)
    claims = {"iss": issuer, "sub": "1", "email": "person@example.com", "name": "Person",
              "aud": list(audience), "ver": 0, "iat": now, "exp": now + expires_in}
    return jwt.encode(claims, key, algorithm="EdDSA")


def reddit_post(flair=None, selftext="", reddit_id="abc", score=1, comments=0, hours_old=48):
    """One of the subreddit's posts, as the bot reads it: its flair (the site), its text (the list, then the link), and
    its engagement (a score of 1 is the bot's own upvote alone)."""
    posted = datetime.now(UTC) - timedelta(hours=hours_old)
    return SimpleNamespace(id=reddit_id, link_flair_text=flair, selftext=selftext, title="10 Facts About Owls",
                           permalink=f"/r/buzzfeedbot/comments/{reddit_id}/", created_utc=posted.timestamp(),
                           score=score, num_comments=comments)


def midday(day: date) -> float:
    """A moment of that day (UTC), as Reddit gives one."""
    return datetime.combine(day, time(12), UTC).timestamp()


def traffic_day(day: date, unique: int, visits: int, joined: int) -> list[int]:
    """A day of the subreddit's traffic, as Reddit gives it."""
    return [int(datetime.combine(day, time(), UTC).timestamp()), unique, visits, joined]


def fake_reddit(posts=(), comments=(), removals=(), traffic=(), members=8_640):
    """Reddit as the bot uses it: the subreddit's newest posts (newest first), its insights (its comments and its
    moderation log, newest first, its traffic by day, and its members), posting, and messaging someone. ``traffic`` or
    ``removals`` can be the error Reddit answers with."""
    reddit = SimpleNamespace(asked=[], submitted=[], messages=[])

    def subreddit(name):
        def new(limit):
            reddit.asked.append((name, limit))
            return iter(list(posts)[:limit])

        def submit(title, selftext):
            post = SimpleNamespace(id="new", title=title, selftext=selftext, flair=None,
                                   permalink=f"/r/{name}/comments/new/")
            post.mod = SimpleNamespace(flair=lambda text: setattr(post, "flair", text))
            reddit.submitted.append(post)
            return post

        def give_traffic():
            if isinstance(traffic, Exception):
                raise traffic
            return {"day": list(traffic), "hour": [], "month": []}

        def log(action, limit):
            if isinstance(removals, Exception):
                raise removals
            return iter([entry for entry in removals if entry.action == action][:limit])

        return SimpleNamespace(new=new, submit=submit, subscribers=members, traffic=give_traffic,
                               comments=lambda limit: iter(list(comments)[:limit]), mod=SimpleNamespace(log=log))

    reddit.subreddit = subreddit
    reddit.redditor = lambda name: SimpleNamespace(message=lambda subject, text: reddit.messages.append((name, subject, text)))
    return reddit
