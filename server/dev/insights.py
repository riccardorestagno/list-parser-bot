"""Prints the subreddit's insights as Reddit gives them right now, to hold against Reddit's own Insights page.

From server/:
    python -m dev.insights

Only reads, the way server/.env says to reach Reddit (LISTBOT_REDDIT_THROUGH): it posts nothing and records nothing. The members' change and those
who left stay unknown here, since they come from the days the sweeps kept.
"""
import json
from datetime import timedelta

import settings  # noqa: F401  (first: loads server/.env before the modules below read it)

from bot.helpers.reddit import read_activity
from services.insights import DAYS_NEEDED, PERIODS, period_summary
from services.runs import utc_now


def main() -> None:
    today = utc_now().date()
    days = read_activity(today - timedelta(days=DAYS_NEEDED))
    counted = [day for day, activity in days.items() if activity.visits is not None]
    print(f"Reddit gave the visits of {len(counted)} days, {min(counted)} to {max(counted)}. The latest:" if counted
          else "Reddit gave no visits: this account may not see the subreddit's traffic, or Reddit no longer gives it.")
    # A latest day far below the others is one Reddit hadn't finished counting
    for day in sorted(counted, reverse=True)[:5]:
        print(f"  {day}: {days[day].visits} visits, {days[day].unique_visitors} unique, {days[day].joined} joined")
    for length in PERIODS:
        print(json.dumps(period_summary(days, today, length), indent=2))


if __name__ == "__main__":
    main()
