"""The subreddit's insights: its visits, members, posts and comments over the past 7 and 30 days, each against as many
days before, as Reddit's own Insights page shows them to a moderator.

``services/sweep.py`` keeps each day's numbers after a sweep (``bot/helpers/reddit.py`` reads them), and the periods
are added up from the days kept. Only full days count, in UTC as Reddit counts them. Reddit gives the number of members
as it is now and never how many left, so both the members' change and those who left come from the numbers kept here:
they show once the days kept go back far enough.
"""
from dataclasses import asdict, fields
from datetime import date, datetime, timedelta
from typing import Any

from bot.helpers.activity import DayActivity
from db.session import connect
from services.runs import timestamp, utc_now

# The periods the dashboard offers, in days
PERIODS = (7, 30)
# Reddit counts a day's visits a day or two late: a period ends on its latest day counted, if no older than this
MAX_LAG_DAYS = 3
# The longest period and the one before it, however late it ends
DAYS_NEEDED = 2 * max(PERIODS) + MAX_LAG_DAYS
# Days read again by each sweep: a post is sometimes removed days later
READ_AGAIN_DAYS = 3
KEEP_DAYS = 90

NUMBERS = [field.name for field in fields(DayActivity)]
NOT_KEPT = DayActivity()


def read_since() -> date:
    """The day to read the subreddit from: a little before the latest kept whole, or far enough back for every period.
    A day Reddit gave only in part isn't whole, so what a sweep missed is read by the next one that can."""
    today = utc_now().date()
    conn = connect()
    try:
        # Not the visits: Reddit gives every day's each time
        latest = conn.execute(
            "SELECT MAX(day) AS day FROM subreddit_days WHERE posts IS NOT NULL AND posts_removed IS NOT NULL"
            " AND comments IS NOT NULL AND comments_removed IS NOT NULL").fetchone()["day"]
    finally:
        conn.close()
    earliest = today - timedelta(days=DAYS_NEEDED)
    return max(earliest, date.fromisoformat(latest) - timedelta(days=READ_AGAIN_DAYS)) if latest else earliest


def record_days(days: dict[date, DayActivity]) -> None:
    """Keep what a sweep read of each day, over what an earlier one read, and let the oldest go. A number Reddit
    didn't give this time stays as it was."""
    checked_at = timestamp(utc_now())
    rows = [{"day": day.isoformat(), "checked_at": checked_at, **asdict(activity)} for day, activity in days.items()]
    if not rows:
        return
    conn = connect()
    try:
        conn.executemany(
            """
            INSERT INTO subreddit_days (day, visits, unique_visitors, joined, members, posts, posts_removed, comments,
                comments_removed, checked_at)
            VALUES (:day, :visits, :unique_visitors, :joined, :members, :posts, :posts_removed, :comments,
                :comments_removed, :checked_at)
            ON CONFLICT (day) DO UPDATE SET
                visits = COALESCE(excluded.visits, visits),
                unique_visitors = COALESCE(excluded.unique_visitors, unique_visitors),
                joined = COALESCE(excluded.joined, joined),
                members = COALESCE(excluded.members, members),
                posts = COALESCE(excluded.posts, posts),
                posts_removed = COALESCE(excluded.posts_removed, posts_removed),
                comments = COALESCE(excluded.comments, comments),
                comments_removed = COALESCE(excluded.comments_removed, comments_removed),
                checked_at = excluded.checked_at
            """,
            rows,
        )
        conn.execute("DELETE FROM subreddit_days WHERE day < ?",
                     ((utc_now().date() - timedelta(days=KEEP_DAYS)).isoformat(),))
        conn.commit()
    finally:
        conn.close()


def kept_days() -> tuple[dict[date, DayActivity], str | None]:
    """Each day kept, and when a sweep last read the subreddit (None before any did)."""
    conn = connect()
    try:
        rows = conn.execute("SELECT * FROM subreddit_days ORDER BY day DESC LIMIT ?", (KEEP_DAYS + 1,)).fetchall()
    finally:
        conn.close()
    days = {date.fromisoformat(row["day"]): DayActivity(**{number: row[number] for number in NUMBERS}) for row in rows}
    return days, max((row["checked_at"] for row in rows), default=None)


def number_on(days: dict[date, DayActivity], number: str, day: date) -> int | None:
    return getattr(days.get(day, NOT_KEPT), number)


def last_day(days: dict[date, DayActivity], number: str, today: date) -> date:
    """The latest full day with this number: yesterday, or a little earlier while Reddit hasn't counted it yet."""
    yesterday = today - timedelta(days=1)
    recent = (today - timedelta(days=back) for back in range(1, MAX_LAG_DAYS + 1))
    return next((day for day in recent if number_on(days, number, day) is not None), yesterday)


def total(days: dict[date, DayActivity], number: str, last: date, length: int) -> int | None:
    """The number added up over the ``length`` days ending on ``last``; None when any of them lacks it, rather than a
    total that reads as a quiet week."""
    numbers = [number_on(days, number, last - timedelta(days=back)) for back in range(length)]
    return None if None in numbers else sum(numbers)


def change(now: int | None, before: int | None) -> int | None:
    return None if now is None or before is None else now - before


def summed(days: dict[date, DayActivity], number: str, today: date, length: int) -> dict[str, int | None]:
    """A number over the period, and how much more or less that is than over as many days before."""
    last = last_day(days, number, today)
    now = total(days, number, last, length)
    return {"total": now, "change": change(now, total(days, number, last - timedelta(days=length), length))}


def member_numbers(days: dict[date, DayActivity], today: date, length: int) -> dict[str, int | None]:
    """How many members there are, and how that came about over the period: as many left as joined beyond the change."""
    last = last_day(days, "joined", today)
    joined = total(days, "joined", last, length)
    gained = change(number_on(days, "members", last), number_on(days, "members", last - timedelta(days=length)))
    latest = max((day for day, activity in days.items() if activity.members is not None), default=today)
    return {
        "total": number_on(days, "members", latest),
        "change": gained,
        "joined": joined,
        # Counted at slightly different times of the day, the two can disagree by a few: never fewer than none
        "left": None if joined is None or gained is None else max(joined - gained, 0),
    }


def period_summary(days: dict[date, DayActivity], today: date, length: int) -> dict[str, Any]:
    """The four numbers over the ``length`` days before today."""
    unique = summed(days, "unique_visitors", today, length)["total"]
    return {
        "days": length,
        "visits": {**summed(days, "visits", today, length),
                   "average_unique_visitors": None if unique is None else round(unique / length)},
        "members": member_numbers(days, today, length),
        "posts": {**summed(days, "posts", today, length),
                  "removed": summed(days, "posts_removed", today, length)["total"]},
        "comments": {**summed(days, "comments", today, length),
                     "removed": summed(days, "comments_removed", today, length)["total"]},
    }


def insights_summary() -> dict[str, Any]:
    """Every period the dashboard offers, from the days the sweeps kept: as of the latest to read the subreddit, which
    the dashboard names."""
    days, checked_at = kept_days()
    today = datetime.fromisoformat(checked_at).date() if checked_at else utc_now().date()
    return {"periods": [period_summary(days, today, length) for length in PERIODS], "checked_at": checked_at}
