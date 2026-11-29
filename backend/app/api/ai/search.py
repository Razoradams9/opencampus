from typing import Annotated

from fastapi import APIRouter, Query

from app.ai import retrieval
from app.api.deps import CurrentTenant, DbSession
from app.schemas.ai import SearchResponse, SearchResult

router = APIRouter()


@router.get("/search", response_model=SearchResponse)
def search(tenant: CurrentTenant, db: DbSession, q: Annotated[str, Query(min_length=2, max_length=300)], limit: Annotated[int, Query(ge=1, le=20)] = 10):
    """Search the academic records the caller may see (no model involved).
    Same scope and ranking the assistant uses for grounding."""
    found = retrieval.retrieve(db, tenant, q, limit=limit)
    return SearchResponse(
        query=found.query,
        intents=sorted(found.intents),
        results=[
            SearchResult(tag=r.tag, kind=r.kind, id=r.id, title=r.title, subject=r.subject, subject_id=r.subject_id, detail=r.detail,
                         excerpt=r.text[:400], rank=round(r.rank, 4))
            for r in found.records
        ],
    )
