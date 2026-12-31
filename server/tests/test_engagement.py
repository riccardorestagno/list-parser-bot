"""Engagement: the share of turns each site earns with its posts' upvotes and comments, the order the sweeps search the
sites in because of it, and /engagement as the dashboard shows it."""
from datetime import timedelta

import pytest

import bot.controller as controller
from bot import config
from bot.helpers.engagement import order_sites, site_shares
from bot.helpers.enums import ArticleType
from bot.helpers.post import Article, Post, RedditPost
from schemas.enums import RunStatus
from services import engagement, runs
from services.sweep import run_sweep
from support import fake_reddit, reddit_post

SITES = ["Business Insider", "BuzzFeed", "Cracked", "Screen Rant"]
NOW = runs.utc_now()


def post(site: str | None, comments: int = 0, upvotes: int = 0, hours_old: int = 48,
         reddit_id: str | None = None) -> RedditPost:
    """One of the bot's posts, ``hours_old`` hours old: settled past config.engagement_settled_hours (24)."""
    reddit_id = reddit_id or f"{site}-{hours_old}-{comments}-{upvotes}"
    return RedditPost(reddit_id, site, f"10 Facts From {site}",
                      f"https://www.reddit.com/r/buzzfeedbot/comments/{reddit_id}/",
                      NOW - timedelta(hours=hours_old), upvotes + 1, comments)


@pytest.fixture
def four_sites(monkeypatch):
    monkeypatch.setattr(config, "active_parsers", {site: True for site in ArticleType if site != ArticleType.All})


# The ordering itself


def test_without_engagement_every_site_has_an_equal_share():
    shares = site_shares(SITES, [post("Cracked"), post("BuzzFeed")], NOW)
    assert shares == pytest.approx({site: 0.25 for site in SITES})


def test_a_site_whose_posts_earn_more_has_a_larger_share_and_goes_first_even_having_posted_last():
    posts = [post("BuzzFeed", comments=10), post("Cracked"), post("Screen Rant"), post("Business Insider")]
    shares = site_shares(SITES, posts, NOW)
    assert sum(shares.values()) == pytest.approx(1)
    assert shares["BuzzFeed"] > shares["Cracked"] == pytest.approx(shares["Screen Rant"])
    assert order_sites(SITES, posts, NOW)[0] == "BuzzFeed"


def test_posts_too_new_to_have_settled_dont_count():
    posts = [post("BuzzFeed", comments=10, hours_old=2), post("Cracked"), post("Screen Rant"), post("Business Insider")]
    assert site_shares(SITES, posts, NOW) == pytest.approx({site: 0.25 for site in SITES})
    # So the sites simply take turns: BuzzFeed posted last, so it's tried last
    assert order_sites(SITES, posts, NOW) == ["Business Insider", "Screen Rant", "Cracked", "BuzzFeed"]


def test_every_site_keeps_its_minimum_share(monkeypatch):
    monkeypatch.setattr("bot.helpers.engagement.engagement_prior_posts", 0)  # nothing pulls the others up
    posts = [post("BuzzFeed", comments=500, upvotes=500)] + [post(site) for site in SITES if site != "BuzzFeed"]
    shares = site_shares(SITES, posts, NOW)
    assert all(share >= config.min_site_share for share in shares.values())
    assert min(shares.values()) == pytest.approx(config.min_site_share, abs=0.01)
    assert sum(shares.values()) == pytest.approx(1)


def test_a_site_ahead_of_its_share_waits_its_turn():
    # BuzzFeed earns more, but has had far more than its share of the latest posts
    posts = [post("BuzzFeed", comments=3, reddit_id=f"b{n}") for n in range(10)] + [post("Cracked")]
    assert order_sites(SITES, posts, NOW)[-1] == "BuzzFeed"


def test_only_the_latest_posts_count_as_turns(monkeypatch):
    monkeypatch.setattr("bot.helpers.engagement.site_turns_window", 2)
    posts = [post("Cracked", reddit_id="c1")] + [post("BuzzFeed", reddit_id=f"b{n}") for n in range(4)]
    # One turn each in the window, so BuzzFeed, which posted longer ago, goes first: its older posts don't count
    assert order_sites(["BuzzFeed", "Cracked"], posts, NOW) == ["BuzzFeed", "Cracked"]


def test_with_no_pull_a_site_without_settled_posts_gets_the_overall_average(monkeypatch):
    monkeypatch.setattr("bot.helpers.engagement.engagement_prior_posts", 0)
    shares = site_shares(SITES, [post("BuzzFeed", comments=4), post("Cracked", hours_old=1)], NOW)
    assert shares == pytest.approx({site: 0.25 for site in SITES})


def test_the_dashboard_goes_by_the_posts_the_latest_sweep_read(no_posts):
    engagement.record_posts([post("Cracked", reddit_id="gone"), post("Cracked", reddit_id="kept")])
    engagement.record_posts([post("Cracked", reddit_id="kept")], checked_at=NOW + timedelta(minutes=90))
    assert [kept.reddit_id for kept in engagement.latest_posts(10)[0]] == ["kept"]


def test_posts_without_a_sites_flair_are_left_out():
    posts = [post(None, comments=50), post("Polygon", comments=50), post("Cracked")]
    assert site_shares(SITES, posts, NOW) == pytest.approx({site: 0.25 for site in SITES})


# What the sweeps keep, and /engagement


def test_none_read_yet(client, no_posts, four_sites):
    summary = client.get("/engagement").json()
    assert [site["site"] for site in summary["sites"]] == SITES
    assert all(site["posts"] == 0 and site["average_upvotes"] is None for site in summary["sites"])
    assert summary["top_posts"] == []
    assert summary["checked_at"] is None
    assert summary["settled_hours"] == config.engagement_settled_hours


def test_each_site_and_the_best_posts(client, no_posts, four_sites):
    engagement.record_posts([
        post("BuzzFeed", comments=4, upvotes=6, reddit_id="b1"),
        post("BuzzFeed", comments=0, upvotes=2, reddit_id="b2"),
        post("BuzzFeed", comments=9, hours_old=1, reddit_id="b3"),  # too new for the averages
        post("Cracked", reddit_id="c1"),
    ])
    summary = client.get("/engagement").json()
    # In the order the next sweep searches them: those yet to post first, BuzzFeed with three turns last
    assert [site["site"] for site in summary["sites"]] == ["Business Insider", "Screen Rant", "Cracked", "BuzzFeed"]
    buzzfeed = summary["sites"][-1]
    assert buzzfeed["share"] > summary["sites"][2]["share"]  # it earns the most
    assert (buzzfeed["posts"], buzzfeed["settled_posts"]) == (3, 2)
    assert (buzzfeed["average_upvotes"], buzzfeed["average_comments"]) == (4, 2)
    assert [top["title"] for top in summary["top_posts"]] == ["10 Facts From BuzzFeed"] * 3  # Cracked's earned nothing
    assert summary["top_posts"][0]["upvotes"] == 6
    assert summary["checked_at"] is not None


def test_a_post_read_again_is_updated_and_only_the_bots_are_kept(no_posts):
    engagement.record_posts([post("Cracked", reddit_id="a"), post(None, reddit_id="b"), post("Polygon", reddit_id="c")])
    engagement.record_posts([post("Cracked", comments=5, reddit_id="a")])
    [kept], _ = engagement.latest_posts(10)
    assert (kept.reddit_id, kept.comments) == ("a", 5)


def test_only_the_newest_posts_are_kept(no_posts, monkeypatch):
    monkeypatch.setattr(engagement, "KEEP_POSTS", 2)
    engagement.record_posts([post("Cracked", hours_old=hours, reddit_id=f"{hours}h") for hours in (40, 30, 50)])
    posts, _ = engagement.latest_posts(10)
    assert [kept.reddit_id for kept in posts] == ["30h", "40h"]


def test_a_posted_run_shows_its_posts_engagement(client, no_runs, no_posts):
    read = post("Cracked", comments=2, upvotes=5, reddit_id="owls")
    run_id = runs.start_run()
    runs.finish_run(run_id, RunStatus.POSTED, ["Cracked"],
                    post=Post("Cracked", read.title, "https://www.cracked.com/owls", read.reddit_url))
    assert client.get("/runs").json()["runs"][0]["post"]["upvotes"] is None  # no sweep has read it yet

    engagement.record_posts([read])
    assert {key: runs.get_run(run_id)["post"][key] for key in ("upvotes", "comments")} == {"upvotes": 5, "comments": 2}


def test_after_a_sweep_posts_the_dashboard_counts_its_turn(client, no_runs, no_posts, four_sites, monkeypatch):
    # Each site but BuzzFeed posted a while ago, so BuzzFeed is searched first, and has a list to post
    reddit = fake_reddit([reddit_post(site, reddit_id=site, hours_old=48 + n)
                          for n, site in enumerate(["Cracked", "Screen Rant", "Business Insider"])])
    monkeypatch.setattr(controller, "connect_to_reddit", lambda: reddit)
    monkeypatch.setattr("bot.helpers.reddit.connect_with_praw", lambda: reddit)  # reading the insights signs in again
    found = (Article("21 Owls", "https://www.buzzfeed.com/owls"), "1. A\n")
    monkeypatch.setattr(controller, "find_new_list",
                        lambda website, posted_before: found if website == ArticleType.BuzzFeed else None)
    assert runs.get_run(run_sweep())["post"]["site"] == "BuzzFeed"

    # Its post is the newest now, so the next sweep tries BuzzFeed last, and the dashboard says so
    summary = client.get("/engagement").json()
    assert [site["site"] for site in summary["sites"]] == ["Business Insider", "Screen Rant", "Cracked", "BuzzFeed"]
    assert next(site for site in summary["sites"] if site["site"] == "BuzzFeed")["posts"] == 1


def test_engagement_needs_a_sign_in(anonymous_client):
    assert anonymous_client.get("/engagement").status_code == 401
