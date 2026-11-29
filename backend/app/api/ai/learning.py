from typing import Annotated

from fastapi import APIRouter, Depends

from app.ai import learning
from app.ai.providers import get_provider
from app.ai.providers.base import LLMProvider
from app.api.deps import AppSettings, CurrentTenant, DbSession
from app.schemas.learning import PlanExplanation, StudyOverview

router = APIRouter()
Provider = Annotated[LLMProvider | None, Depends(get_provider)]


@router.get("/learning/overview", response_model=StudyOverview)
def overview(tenant: CurrentTenant, db: DbSession):
    """The student's own study overview and rule-based recommendations
    (no model involved; works with AI off)."""
    return learning.overview(db, tenant)


@router.post("/learning/plan", response_model=PlanExplanation)
def plan(tenant: CurrentTenant, db: DbSession, settings: AppSettings, provider: Provider):
    """Optional: the model rewrites the current recommendations as a short
    plan. It sees only those recommendations."""
    return learning.explain_plan(db, settings, provider, tenant)
