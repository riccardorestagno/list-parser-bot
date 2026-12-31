"""Reddit through the app in devvit/, which runs on Reddit and answers the bot's requests (Devvit's External Endpoints).

Only bot/helpers/reddit.py uses this. The app remembers what it posted and gives back the post already made when asked
again, so a request whose answer was lost is simply sent again.
"""
import time
from dataclasses import dataclass, fields
from typing import Any

import requests

from bot.helpers.post import AlreadyPosted
from settings import DEVVIT_TOKEN, DEVVIT_URL

# Seconds before each further try. A request to the app can run for 30 seconds: the last try comes after that, so a
# post still being made is found
PAUSES = (5, 35)
# Reddit having a moment, more requests than the app may get, or (409) an earlier request that may have made the post
TRY_AGAIN = {409, 429, 500, 502, 503, 504}


class DevvitError(Exception):
    """The app, or Reddit in front of it, answered with something other than what was asked."""

    def __init__(self, status: int, message: str):
        super().__init__(f"Reddit's app answered with HTTP {status}" + (f": {message}" if message else ""))
        self.status = status


@dataclass(frozen=True)
class DevvitSubmission:
    """One of the subreddit's posts, under the names PRAW gives a submission's fields, so both read the same."""

    id: str
    title: str
    selftext: str
    link_flair_text: str | None
    permalink: str
    created_utc: float
    score: int
    num_comments: int


def read_submission(post: dict[str, Any]) -> DevvitSubmission:
    """A post as the app gives it. One lacking a field is an error, never a post that reads as having no link."""

    return DevvitSubmission(**{field.name: post[field.name] for field in fields(DevvitSubmission)})


def error_message(response: requests.Response) -> str:
    """What the app says went wrong; nothing when it wasn't the app that answered."""

    try:
        return str(response.json()["error"])
    except (ValueError, KeyError, TypeError):
        return ""


class DevvitApp:
    """The app, as installed on the subreddit whose address the settings give."""

    def __init__(self):
        if not DEVVIT_URL or not DEVVIT_TOKEN:
            raise RuntimeError("Reddit's app isn't set up: it needs LISTBOT_DEVVIT_URL and LISTBOT_DEVVIT_TOKEN "
                               "(server/.env.example)")
        if not DEVVIT_URL.startswith("https://"):
            raise RuntimeError("LISTBOT_DEVVIT_URL must start with https://")
        # requests puts a header it refuses in its error, which is recorded and sent to the moderator
        if not DEVVIT_TOKEN.isascii() or not DEVVIT_TOKEN.isprintable() or " " in DEVVIT_TOKEN:
            raise RuntimeError("LISTBOT_DEVVIT_TOKEN has a character a token can't have")

    def recent_posts(self, limit: int) -> list[DevvitSubmission]:
        """The subreddit's newest posts, newest first."""

        return [read_submission(post) for post in self._ask("recent-posts", {"limit": limit})[0]["posts"]]

    def post_list(self, title: str, text: str, link: str, flair: str) -> DevvitSubmission:
        """Posts the text with its flair. Raises AlreadyPosted when the post isn't this call's, and an error when the
        post is up but its flair can't be set, as the order of the sites reads the flairs."""

        body = {"title": title, "text": text, "link": link, "flair": flair}
        answer, tries = self._ask("post-list", body)
        # After a lost answer, the post already made is the one an earlier try made
        if answer["post"] is None or (not answer["created"] and tries == 1):
            raise AlreadyPosted(link)
        post = read_submission(answer["post"])
        if not post.link_flair_text:
            time.sleep(PAUSES[0])
            again, _ = self._ask("post-list", body)
            if not again["post"] or not again["post"]["link_flair_text"]:
                raise RuntimeError(f"Posted https://www.reddit.com{post.permalink}, but Reddit's app couldn't set its "
                                   "flair: its account must be a moderator who may")
        return post

    def _ask(self, endpoint: str, body: dict[str, Any]) -> tuple[dict[str, Any], int]:
        """The app's answer and how many tries it took, asking again when it couldn't give one. In the end,
        raises what went wrong: the cause, rather than the 409 the tries after it get."""

        cause: Exception | None = None
        for tries, pause in enumerate((*PAUSES, None), start=1):
            try:
                return self._send(endpoint, body), tries
            except (DevvitError, requests.exceptions.ConnectionError, requests.exceptions.Timeout) as error:
                if isinstance(error, DevvitError) and error.status not in TRY_AGAIN:
                    raise
                if cause is None or not (isinstance(error, DevvitError) and error.status == 409):
                    cause = error
            if pause is not None:
                print(f"Reddit's app didn't answer {endpoint}, trying again in {pause} s: {cause}")
                time.sleep(pause)
        raise cause

    def _send(self, endpoint: str, body: dict[str, Any]) -> dict[str, Any]:
        try:
            # No redirects: one would send the list somewhere else
            response = requests.post(f"{DEVVIT_URL}/external/{endpoint}", json=body, timeout=60, allow_redirects=False,
                                     headers={"Authorization": f"bearer {DEVVIT_TOKEN}", "Accept": "application/json"})
        except requests.exceptions.ChunkedEncodingError as error:
            # An answer cut off is a lost connection, which requests doesn't count among them
            raise requests.exceptions.ConnectionError(str(error)) from error
        if response.status_code != 200:
            raise DevvitError(response.status_code, error_message(response))
        return response.json()
