from fastapi import APIRouter

from schemas.insights import Insights
from services.insights import insights_summary

router = APIRouter(prefix="/insights", tags=["insights"])


@router.get("", response_model=Insights)
def get_insights():
    """The subreddit's visits, members, posts and comments over the past 7 and 30 days."""
    return Insights(**insights_summary())
