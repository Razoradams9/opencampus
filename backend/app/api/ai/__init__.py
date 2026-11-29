"""/api/ai: the AI layer (M6). Every route needs an active membership; the
institution and user come from the session, never from the request."""

from fastapi import APIRouter

from app.api.ai import assistant, learning, search

router = APIRouter(prefix="/ai", tags=["ai"])
router.include_router(assistant.router)
router.include_router(search.router)
router.include_router(learning.router)
