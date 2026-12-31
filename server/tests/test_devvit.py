"""Reddit through the app in devvit/: which of the two ways the bot takes, what it asks the app, and what it makes of
the answers. The app itself is tested in devvit/; here the tests answer for it."""
import json
from datetime import date, datetime, timedelta, UTC

import praw
import pytest
import requests

import bot.controller as controller
import bot.helpers.devvit as devvit
import bot.helpers.list_validation_methods as lvm
import bot.helpers.reddit as reddit_helper
from bot.helpers.activity import DayActivity
from bot.helpers.devvit import DevvitApp, DevvitError
from bot.helpers.enums import ArticleType
from bot.helpers.post import Article
from services import runs
from services.sweep import describe, is_temporary, run_sweep
from support import fake_reddit, midday

URL = "https://list-parser-bot-abc123-external.devvit.net"
TOKEN = "devvit_at_not-to-be-shown"
LINK = "https://www.cracked.com/owls"


def app_post(**over) -> dict:
    """One of the subreddit's posts as the app gives it (devvit/src/server/posts.ts)."""
    return {"id": "abc", "title": "10 Bats", "selftext": "1. A\n\n[Link to article](https://www.cracked.com/bats)",
            "link_flair_text": "Cracked", "permalink": "/r/buzzfeedbot/comments/abc/10_bats/",
            "created_utc": 1799150400, "score": 7, "num_comments": 2, **over}


MADE = app_post(id="new", title="3 Owl Facts", permalink="/r/buzzfeedbot/comments/new/3_owl_facts/")


def answer(status: int, body) -> requests.Response:
    response = requests.Response()
    response.status_code, response.url = status, f"{URL}/external/post-list"
    response._content = body if isinstance(body, bytes) else json.dumps(body).encode()
    return response


class App:
    """What the app was asked, and its next answers: a response each, or the error the request ends with."""

    def __init__(self):
        self.asked, self.sent, self.answers, self.pauses = [], [], [], []

    def post(self, url, json, **options):
        self.asked.append((url.removeprefix(f"{URL}/external/"), json))
        self.sent.append(options)
        given = self.answers.pop(0)
        if isinstance(given, Exception):
            raise given
        return given


@pytest.fixture
def app(monkeypatch) -> App:
    """The bot set to reach Reddit through the app, and never through PRAW."""
    app = App()
    monkeypatch.setattr(devvit, "DEVVIT_URL", URL)
    monkeypatch.setattr(devvit, "DEVVIT_TOKEN", TOKEN)
    monkeypatch.setattr(devvit.requests, "post", app.post)
    monkeypatch.setattr(devvit.time, "sleep", app.pauses.append)
    monkeypatch.setattr(reddit_helper, "REDDIT_THROUGH", "devvit")
    monkeypatch.setattr(praw, "Reddit", lambda **account: pytest.fail("signed in through PRAW"))
    return app


def post_owls():
    return reddit_helper.post_to_reddit("3 Owl Facts", "1. A\n2. B\n3. C\n", LINK, ArticleType.Cracked,
                                        reddit_helper.connect_to_reddit())


def test_praw_is_used_unless_the_settings_say_otherwise(monkeypatch):
    for name in ("CLIENT_ID", "CLIENT_SECRET", "USER_AGENT", "USERNAME", "PASSWORD"):
        monkeypatch.setattr(reddit_helper, f"REDDIT_{name}", "made up")
    monkeypatch.setattr(praw, "Reddit", lambda **account: "praw")
    assert reddit_helper.REDDIT_THROUGH == "praw"
    assert reddit_helper.connect_to_reddit() == "praw"


def test_a_setting_that_names_neither_stops_the_sweep(monkeypatch):
    monkeypatch.setattr(reddit_helper, "REDDIT_THROUGH", "devit")
    with pytest.raises(RuntimeError, match="LISTBOT_REDDIT_THROUGH"):
        reddit_helper.connect_to_reddit()


@pytest.mark.parametrize("name, value", [
    ("DEVVIT_URL", ""), ("DEVVIT_TOKEN", ""),
    ("DEVVIT_URL", "http://list-parser-bot-abc123-external.devvit.net"),  # the token would go in the clear
    ("DEVVIT_TOKEN", f"{TOKEN}\nx"), ("DEVVIT_TOKEN", f"bearer {TOKEN}"),
])
def test_an_app_set_up_wrong_says_so_without_the_token(app, monkeypatch, name, value):
    monkeypatch.setattr(devvit, name, value)
    with pytest.raises(RuntimeError) as error:
        DevvitApp()
    assert "LISTBOT_DEVVIT" in str(error.value) and TOKEN not in str(error.value)
    assert app.asked == []


def test_the_subreddits_posts_read_like_praws(app):
    app.answers = [answer(200, {"posts": [app_post(), app_post(id="own", selftext="", link_flair_text=None)]})]
    posts = reddit_helper.recent_posts(reddit_helper.connect_to_reddit())
    assert app.asked == [("recent-posts", {"limit": 100})]
    assert app.sent[0]["headers"]["Authorization"] == f"bearer {TOKEN}"
    assert app.sent[0]["allow_redirects"] is False

    read = reddit_helper.read_post(posts[0])
    assert (read.reddit_id, read.site, read.score, read.comments) == ("abc", "Cracked", 7, 2)
    assert read.reddit_url == "https://www.reddit.com/r/buzzfeedbot/comments/abc/10_bats/"
    assert lvm.post_previously_made("https://www.cracked.com/bats", posts)
    assert not lvm.post_previously_made(LINK, posts)


def test_a_post_without_its_text_is_an_error_not_an_article_never_posted(app):
    post = app_post()
    del post["selftext"]
    app.answers = [answer(200, {"posts": [post]})]
    with pytest.raises(KeyError):
        DevvitApp().recent_posts(100)


def test_the_app_is_given_the_text_praw_would_post(app, monkeypatch):
    app.answers = [answer(200, {"created": True, "post": MADE})]
    made = post_owls()
    [(endpoint, sent)] = app.asked
    assert endpoint == "post-list"
    assert sent == {"title": "3 Owl Facts", "text": f"1. A\n2. B\n3. C\n\n[Link to article]({LINK})", "link": LINK,
                    "flair": "Cracked"}

    reddit = fake_reddit()
    by_praw = reddit_helper.post_to_reddit("3 Owl Facts", "1. A\n2. B\n3. C\n", LINK, ArticleType.Cracked, reddit)
    assert (reddit.submitted[0].title, reddit.submitted[0].selftext, reddit.submitted[0].flair) == \
        (sent["title"], sent["text"], sent["flair"])
    assert (made.reddit_id, made.site, made.title, made.score, made.comments) == \
        (by_praw.reddit_id, by_praw.site, by_praw.title, by_praw.score, by_praw.comments)
    assert made.reddit_url == "https://www.reddit.com/r/buzzfeedbot/comments/new/3_owl_facts/"


@pytest.mark.parametrize("lost", [
    requests.exceptions.ReadTimeout("Read timed out"),
    requests.exceptions.ConnectionError("Connection reset"),
    requests.exceptions.ChunkedEncodingError("Connection broken"),
    answer(502, {"error": "upstream request timeout"}),
    answer(503, b"<html>Service Unavailable</html>"),
])
def test_a_lost_answer_is_asked_for_again_with_the_same_list(app, lost):
    app.answers = [lost, answer(409, {"error": "may have posted"}), answer(200, {"created": False, "post": MADE})]
    assert post_owls().reddit_id == "new"
    assert app.asked[0] == app.asked[1] == app.asked[2]  # what lets the app know it's the same
    assert sum(app.pauses) > 30  # longer than a request to the app can live


@pytest.mark.parametrize("status", [400, 401, 403, 404, 422, 302])
def test_a_refusal_isnt_asked_again(app, status):
    app.answers = [answer(status, {"error": "Reddit refused the post: SUBREDDIT_NOTALLOWED"})]
    with pytest.raises(DevvitError) as error:
        post_owls()
    assert len(app.asked) == 1
    assert not is_temporary(error.value)
    assert describe(error.value) == (f"Reddit's app answered with HTTP {status}: "
                                     "Reddit refused the post: SUBREDDIT_NOTALLOWED")


def test_when_every_try_fails_the_first_cause_is_told(app):
    unsure = answer(409, {"error": "may have posted"})
    app.answers = [answer(502, {"error": "Reddit is down"}), unsure, unsure]
    with pytest.raises(DevvitError, match="Reddit is down") as error:
        post_owls()
    assert is_temporary(error.value)


def test_an_answer_cut_off_every_time_is_reddit_out_of_reach(app):
    app.answers = [requests.exceptions.ChunkedEncodingError("Connection broken") for _ in range(3)]
    with pytest.raises(requests.exceptions.ConnectionError) as error:
        post_owls()
    assert is_temporary(error.value)


def test_a_fault_of_the_app_is_a_failure_to_hear_about(app):
    app.answers = [answer(500, {"error": "403 Forbidden"}) for _ in range(3)]
    with pytest.raises(DevvitError) as error:
        post_owls()
    assert not is_temporary(error.value)


NO_FLAIR = {**MADE, "link_flair_text": None}


def test_a_flair_that_failed_is_asked_for_again(app):
    app.answers = [answer(200, {"created": True, "post": NO_FLAIR}), answer(200, {"created": False, "post": MADE})]
    assert post_owls().reddit_id == "new"


def test_a_flair_that_cant_be_set_is_an_error_as_with_praw(app):
    app.answers = [answer(200, {"created": True, "post": NO_FLAIR}), answer(200, {"created": False, "post": NO_FLAIR})]
    with pytest.raises(RuntimeError, match="3_owl_facts/, but Reddit's app couldn't set its flair"):
        post_owls()


@pytest.fixture
def owls_to_post(monkeypatch):
    """A sweep that finds the owls on Cracked."""
    monkeypatch.setattr(controller, "get_ordered_article_parsers", lambda latest_posts: [ArticleType.Cracked])
    monkeypatch.setattr(controller, "find_new_list", lambda website, posted_before: None if posted_before(LINK) else (
        Article("3 Owl Facts", LINK), "1. A\n2. B\n3. C\n"))
    monkeypatch.setattr("services.sweep.read_activity", lambda since: {})
    messages = []
    monkeypatch.setattr("services.sweep.send_error_message", messages.append)
    return messages


def test_a_sweep_posts_through_the_app_and_is_recorded(app, owls_to_post, no_runs, no_posts):
    app.answers = [answer(200, {"posts": [app_post()]}), answer(200, {"created": True, "post": MADE})]
    run = runs.get_run(run_sweep())
    assert (run["status"], run["post"]["reddit_url"]) == \
        ("posted", "https://www.reddit.com/r/buzzfeedbot/comments/new/3_owl_facts/")
    assert [endpoint for endpoint, _ in app.asked] == ["recent-posts", "post-list"]
    assert owls_to_post == []


def test_an_app_that_fails_never_hands_over_to_praw(app, owls_to_post, no_runs, no_posts):
    # The fixture fails the test if PRAW signs in
    app.answers = [answer(200, {"posts": []}), answer(403, b"")]
    run = runs.get_run(run_sweep())
    assert (run["status"], run["error"]) == ("failed", "Reddit's app answered with HTTP 403")
    assert len(owls_to_post) == 1
    assert TOKEN not in owls_to_post[0] and TOKEN not in run["error_details"]


def test_an_app_out_of_reach_is_only_recorded(app, owls_to_post, no_runs, no_posts):
    app.answers = [requests.exceptions.ConnectionError("Connection refused") for _ in range(3)]
    assert runs.get_run(run_sweep())["status"] == "unreachable"
    assert owls_to_post == []


def test_a_dry_run_only_reads(app, owls_to_post):
    app.answers = [answer(200, {"posts": []})]
    assert controller.sweep(create_post=False).article_url == LINK
    assert [endpoint for endpoint, _ in app.asked] == ["recent-posts"]


@pytest.mark.parametrize("post", [MADE, None])  # taken down, or deleted
def test_an_article_whose_post_is_gone_is_passed_over(app, owls_to_post, monkeypatch, post):
    monkeypatch.setattr(controller, "get_ordered_article_parsers",
                        lambda latest_posts: [ArticleType.Cracked, ArticleType.BuzzFeed])
    bats = Article("3 Bat Facts", "https://www.buzzfeed.com/bats")
    monkeypatch.setattr(controller, "find_new_list", lambda website, posted_before: (
        (Article("3 Owl Facts", LINK) if website == ArticleType.Cracked else bats), "1. A\n"))
    app.answers = [answer(200, {"posts": []}), answer(200, {"created": False, "post": post}),
                   answer(200, {"created": True, "post": app_post(id="bats")})]
    assert controller.sweep().article_url == bats.link  # never recorded as the owls posted now


def test_an_error_goes_to_the_modmail(app):
    app.answers = [answer(200, {"sent": True})]
    reddit_helper.send_error_message("Traceback ...")
    assert app.asked == [("notify", {"subject": "ERROR - r/buzzfeedbot", "text": "Traceback ..."})]


TODAY = datetime.now(UTC).date()


def ago(days: int) -> date:
    return TODAY - timedelta(days=days)


@pytest.fixture
def subreddit_days(app, monkeypatch) -> dict:
    """The app answering by endpoint (and kind of removal) with these."""
    given = {
        "members": answer(200, {"members": 8_640}),
        "posts-since": answer(200, {"posts": [{"created_utc": midday(ago(back)), "removed": gone} for back, gone in
                                              ((0, False), (1, False), (1, True), (2, False), (9, False))]}),
        "removelink": answer(200, {"removals": [{"created_utc": midday(ago(1)), "target_fullname": "t3_a"}]}),
        "spamlink": answer(200, {"removals": [{"created_utc": midday(ago(2)), "target_fullname": "t3_a"}]}),
        "removecomment": answer(200, {"removals": []}),
        "spamcomment": answer(200, {"removals": []}),
        "comments-since": answer(200, {"counted_from": midday(ago(3)), "created_utc": [midday(ago(3)), midday(ago(2))]}),
    }

    def post(url, json, **options):
        app.asked.append((url.removeprefix(f"{URL}/external/"), json))
        return given[json.get("action") or app.asked[-1][0]]
    monkeypatch.setattr(devvit.requests, "post", post)
    return given


def test_the_insights_are_counted_from_what_the_app_gives(app, subreddit_days):
    days = reddit_helper.read_activity(ago(4))
    assert days == {
        TODAY: DayActivity(members=8_640),
        ago(1): DayActivity(posts=1, posts_removed=1, comments=0, comments_removed=0),  # one post removed twice
        ago(2): DayActivity(posts=1, posts_removed=0, comments=1, comments_removed=0),
        # The app began to count comments during that day: how many there were isn't known, nor the day before
        ago(3): DayActivity(posts=0, posts_removed=0, comments=None, comments_removed=0),
        ago(4): DayActivity(posts=0, posts_removed=0, comments=None, comments_removed=0),
    }
    start = datetime.combine(ago(4), datetime.min.time(), UTC).timestamp()
    assert all(asked["since"] == start for endpoint, asked in app.asked if endpoint != "members")


def test_an_app_that_only_just_began_counting_comments_knows_of_none(app, subreddit_days):
    subreddit_days["comments-since"] = answer(200, {"counted_from": midday(TODAY), "created_utc": [midday(TODAY)]})
    assert all(activity.comments is None for activity in reddit_helper.read_activity(ago(4)).values())


def test_a_moderation_log_the_app_may_not_read_leaves_the_rest(app, subreddit_days):
    subreddit_days["removelink"] = answer(403, {"error": "403 Forbidden"})
    yesterday = reddit_helper.read_activity(ago(4))[ago(1)]
    assert (yesterday.posts, yesterday.posts_removed, yesterday.comments_removed) == (1, None, 0)


def test_without_the_app_there_are_no_insights_to_keep(app, subreddit_days):
    subreddit_days["members"] = answer(503, b"")
    with pytest.raises(DevvitError):
        reddit_helper.read_activity(ago(4))
