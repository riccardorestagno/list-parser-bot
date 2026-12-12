"""What the dashboard says about the bot: where it posts, the sites it reads (and any failing), and when it next sweeps."""
from typing import Any

from bot.config import active_sites, subreddit
from services import runs
from services.scheduler import scheduler


def bot_status() -> dict[str, Any]:
    sites = active_sites()
    return {
        "subreddit": subreddit,
        "sites": sites,
        # Cleared by the next sweep that searches the site and finds it working
        "site_problems": runs.site_problems(sites),
        "schedule": scheduler.describe(),
    }
