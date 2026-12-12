from fastapi import APIRouter

from schemas.engagement import Engagement
from services.engagement import engagement_summary

router = APIRouter(prefix="/engagement", tags=["engagement"])


@router.get("", response_model=Engagement)
def get_engagement():
    """How each site's posts do on Reddit, in the order the next sweep searches the sites, and the best posts."""
    return Engagement(**engagement_summary())
