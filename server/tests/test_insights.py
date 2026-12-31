"""The subreddit's insights: what a sweep reads of each day from Reddit, what's kept of it, and /insights as the
dashboard shows it."""
from datetime import date, timedelta
from types import SimpleNamespace

import prawcore
import pytest

import bot.helpers.reddit as reddit_helper
import services.sweep as sweep_module
from bot.helpers.activity import DayActivity
from bot.helpers.reddit import read_activity
from dev import insights as by_hand
from services import insights, runs
from services.sweep import run_sweep
from support import fake_reddit, midday, traffic_day

TODAY = runs.utc_now().date()


def ago(days: int) -> date:
    return TODAY - timedelta(days=days)


def made(days_ago: int, banned_by=None) -> SimpleNamespace:
    """A post or a comment made that many days ago, and who removed it, if someone did."""
    return SimpleNamespace(created_utc=midday(ago(days_ago)), banned_by=banned_by)


def removal(action: str, days_ago: int, of: str) -> SimpleNamespace:
    return SimpleNamespace(action=action, created_utc=midday(ago(days_ago)), target_fullname=of)


def reddit_error(kind, status: int) -> Exception:
    return kind(SimpleNamespace(status_code=status, headers={}))


def every_day(first: int, last: int, **numbers) -> dict[date, DayActivity]:
    """The same numbers each day, from ``first`` days ago to ``last``."""
    return {ago(back): DayActivity(**numbers) for back in range(last, first + 1)}


def shown(client, days: int) -> dict:
    return next(period for period in client.get("/insights").json()["periods"] if period["days"] == days)


# What's read from Reddit


def test_each_day_has_what_reddit_says_of_it():
    reddit = fake_reddit(
        posts=[made(0), made(1), made(1), made(1, banned_by="AutoModerator"), made(9)],  # today isn't over
        comments=[made(2), made(2, banned_by=True)],
        removals=[removal("removelink", 1, "t3_a"), removal("removecomment", 2, "t1_b")],
        traffic=[traffic_day(ago(1), 3_318, 5_570, 3), traffic_day(ago(2), 3_100, 5_373, 2)],
        members=8_640,
    )
    days = read_activity(ago(3), reddit)
    assert days[TODAY] == DayActivity(members=8_640)
    assert days[ago(1)] == DayActivity(visits=5_570, unique_visitors=3_318, joined=3,
                                       posts=2, posts_removed=1, comments=0, comments_removed=0)
    assert days[ago(2)] == DayActivity(visits=5_373, unique_visitors=3_100, joined=2,
                                       posts=0, posts_removed=0, comments=1, comments_removed=1)
    assert min(days) == ago(3)  # not the post of nine days ago


def test_something_a_filter_then_a_moderator_removed_counts_once():
    reddit = fake_reddit(removals=[removal("spamcomment", 1, "t1_a"), removal("removecomment", 1, "t1_a"),
                                   removal("removecomment", 1, "t1_b"), removal("spamcomment", 2, "t1_b")])
    days = read_activity(ago(3), reddit)
    assert (days[ago(1)].comments_removed, days[ago(2)].comments_removed) == (2, 0)


def test_days_reddit_hasnt_counted_yet_arent_quiet_days():
    reddit = fake_reddit(traffic=[traffic_day(TODAY, 0, 0, 0), traffic_day(ago(1), 0, 0, 0),
                                  traffic_day(ago(2), 10, 20, 1), traffic_day(ago(3), 0, 0, 0)])
    days = read_activity(ago(3), reddit)
    assert (days[ago(1)].visits, days[ago(2)].visits, days[ago(3)].visits) == (None, 20, 0)


def test_a_day_still_under_way_isnt_kept_as_a_full_one():
    days = read_activity(ago(3), fake_reddit(traffic=[traffic_day(TODAY, 10, 20, 1), traffic_day(ago(1), 30, 60, 2)]))
    assert (days[TODAY].visits, days[ago(1)].visits) == (None, 60)


def test_a_listing_reddit_cut_short_says_nothing_of_the_days_past_it(monkeypatch):
    monkeypatch.setattr(reddit_helper, "LISTING_CUT_SHORT", 3)
    days = read_activity(ago(9), fake_reddit(posts=[made(0), made(1), made(2)], comments=[made(4)]))
    # The day of the last post listed may have had more of them
    assert (days[ago(1)].posts, days[ago(2)].posts, days[ago(3)].posts) == (1, None, None)
    # One that ended sooner had no more to give
    assert days[ago(9)].comments == 0


@pytest.mark.parametrize("error", [reddit_error(prawcore.exceptions.NotFound, 404),
                                   prawcore.exceptions.RequestException(TimeoutError("Read timed out"), (), {}),
                                   KeyError("day")])
def test_without_the_traffic_the_rest_is_still_read(error):
    days = read_activity(ago(3), fake_reddit(posts=[made(1)], traffic=error))
    assert (days[ago(1)].visits, days[ago(1)].posts, days[TODAY].members) == (None, 1, 8_640)


def test_without_the_moderation_log_the_removed_are_unknown():
    error = reddit_error(prawcore.exceptions.Forbidden, 403)
    days = read_activity(ago(3), fake_reddit(posts=[made(1)], removals=error))
    assert (days[ago(1)].posts, days[ago(1)].posts_removed, days[ago(1)].comments_removed) == (1, None, None)


def test_reddit_out_of_reach_leaves_nothing_to_keep():
    class OutOfReach:
        def subreddit(self, name):
            return self

        def __getattr__(self, name):
            raise reddit_error(prawcore.exceptions.ResponseException, 503)
    with pytest.raises(prawcore.exceptions.ResponseException):
        read_activity(ago(3), OutOfReach())


# What's kept of it


def whole(first: int, last: int) -> dict[date, DayActivity]:
    return every_day(first, last, posts=1, posts_removed=0, comments=0, comments_removed=0)


def test_the_first_read_goes_back_far_enough_for_every_period_and_the_next_only_a_little(no_days):
    assert insights.read_since() == ago(insights.DAYS_NEEDED)
    insights.record_days(whole(60, 1))
    assert insights.read_since() == ago(1 + insights.READ_AGAIN_DAYS)


def test_after_a_long_stop_the_days_missed_are_read(no_days):
    insights.record_days(whole(20, 10))
    assert insights.read_since() == ago(10 + insights.READ_AGAIN_DAYS)


def test_what_reddit_gave_only_in_part_is_read_again(no_days):
    # The first read, without the moderation log: the next goes as far back for it
    insights.record_days(every_day(60, 1, posts=1, comments=0) | {TODAY: DayActivity(members=8_640)})
    assert insights.read_since() == ago(insights.DAYS_NEEDED)


def test_a_day_read_again_keeps_what_reddit_no_longer_gives(no_days):
    insights.record_days({ago(1): DayActivity(visits=100, posts=5, members=8_600)})
    insights.record_days({ago(1): DayActivity(posts=4)})
    assert insights.kept_days()[0] == {ago(1): DayActivity(visits=100, posts=4, members=8_600)}


def test_the_oldest_days_go(no_days):
    insights.record_days(every_day(insights.KEEP_DAYS + 5, 0, posts=1))
    assert min(insights.kept_days()[0]) == ago(insights.KEEP_DAYS)


# /insights


def test_none_read_yet(client, no_days):
    summary = client.get("/insights").json()
    assert [period["days"] for period in summary["periods"]] == [7, 30]
    assert summary["checked_at"] is None
    assert summary["periods"][0]["visits"] == {"total": None, "change": None, "average_unique_visitors": None}


def test_a_period_is_its_full_days_against_as_many_before(client, no_days):
    insights.record_days(every_day(14, 8, visits=10, unique_visitors=5, posts=2, posts_removed=1, comments=1,
                                   comments_removed=0)
                         | every_day(7, 1, visits=12, unique_visitors=6, posts=1, posts_removed=0, comments=2,
                                     comments_removed=3)
                         | {TODAY: DayActivity(visits=999, posts=999, comments=999)})  # still under way
    week = shown(client, 7)
    assert week["visits"] == {"total": 84, "change": 14, "average_unique_visitors": 6}
    assert week["posts"] == {"total": 7, "change": -7, "removed": 0}
    assert week["comments"] == {"total": 14, "change": 7, "removed": 21}
    # Only 14 of its 30 days are known: no total rather than half of one
    assert shown(client, 30)["visits"] == {"total": None, "change": None, "average_unique_visitors": None}


def test_the_longer_period(client, no_days):
    insights.record_days(every_day(60, 31, visits=1) | every_day(30, 1, visits=3))
    assert shown(client, 30)["visits"]["total"] == 90
    assert shown(client, 30)["visits"]["change"] == 60


def test_visits_end_on_the_latest_day_reddit_counted(client, no_days):
    insights.record_days(every_day(9, 3, visits=10) | every_day(2, 0, posts=1))
    assert shown(client, 7)["visits"]["total"] == 70


def test_visits_reddit_stopped_counting_a_while_ago_arent_the_past_weeks(client, no_days):
    insights.record_days(every_day(20, 5, visits=10) | every_day(4, 0, posts=1))
    assert shown(client, 7)["visits"]["total"] is None


def test_who_left_comes_from_the_days_kept(client, no_days):
    insights.record_days(every_day(7, 1, joined=2)
                         | {ago(8): DayActivity(members=8_630), TODAY: DayActivity(members=8_640)})
    # How many there were yesterday isn't known: who joined still is
    assert shown(client, 7)["members"] == {"total": 8_640, "change": None, "joined": 14, "left": None}

    insights.record_days({ago(1): DayActivity(members=8_639)})
    assert shown(client, 7)["members"] == {"total": 8_640, "change": 9, "joined": 14, "left": 5}
    assert shown(client, 30)["members"]["change"] is None


def test_counts_read_apart_never_leave_fewer_than_none(client, no_days):
    insights.record_days(every_day(8, 1, joined=1) | {ago(8): DayActivity(joined=1, members=8_600),
                                                      ago(1): DayActivity(joined=1, members=8_610)})
    assert shown(client, 7)["members"]["left"] == 0


def test_a_period_ends_with_the_last_read(client, no_days, monkeypatch):
    insights.record_days(every_day(8, 1, posts=2) | {TODAY: DayActivity(members=8_640)})
    # Days later, with no sweep since: still the week before the last read, which the dashboard names
    monkeypatch.setattr(insights, "utc_now", lambda: runs.utc_now() + timedelta(days=9))
    assert shown(client, 7)["posts"]["total"] == 14


def test_insights_need_a_sign_in(anonymous_client):
    assert anonymous_client.get("/insights").status_code == 401


# After a sweep


def quiet_sweep(create_post=True, sites=None, posts=None):
    return None


def test_a_sweep_keeps_what_it_read(client, no_runs, no_days, monkeypatch):
    monkeypatch.setattr(sweep_module, "sweep", quiet_sweep)
    traffic = [traffic_day(ago(back), 5, 10, 1) for back in range(1, 60)]
    monkeypatch.setattr(reddit_helper, "connect_with_praw",
                        lambda: fake_reddit(posts=[made(1), made(2)], traffic=traffic))
    run_sweep()
    week = shown(client, 7)
    assert (week["visits"]["total"], week["posts"]["total"], week["members"]["total"]) == (70, 2, 8_640)
    assert client.get("/insights").json()["checked_at"] is not None


def test_insights_reddit_doesnt_give_leave_the_run_recorded(no_runs, no_days, monkeypatch):
    def out_of_reach(since):
        raise reddit_error(prawcore.exceptions.ResponseException, 503)
    monkeypatch.setattr(sweep_module, "sweep", quiet_sweep)
    monkeypatch.setattr(sweep_module, "read_activity", out_of_reach)
    assert runs.get_run(run_sweep())["status"] == "nothing-new"
    assert insights.kept_days() == ({}, None)


def test_a_sweep_reddit_cut_short_doesnt_ask_it_for_more(no_runs, monkeypatch):
    def refused(create_post=True, sites=None, posts=None):
        raise reddit_error(prawcore.exceptions.ResponseException, 503)
    monkeypatch.setattr(sweep_module, "sweep", refused)
    monkeypatch.setattr(sweep_module, "read_activity", lambda since: pytest.fail("asked Reddit again"))
    assert runs.get_run(run_sweep())["status"] == "unreachable"


def test_by_hand_it_says_what_reddit_gives_and_keeps_nothing(no_days, monkeypatch, capsys):
    monkeypatch.setattr(reddit_helper, "connect_with_praw",
                        lambda: fake_reddit(traffic=[traffic_day(ago(back), 5, 10, 1) for back in range(1, 60)]))
    by_hand.main()
    printed = capsys.readouterr().out
    assert "the visits of 59 days" in printed
    assert f"{ago(1)}: 10 visits, 5 unique, 1 joined" in printed
    assert '"total": 70' in printed
    assert insights.kept_days() == ({}, None)
