"""/api/community: communities and discussions (M7.1). Rules: services/community.py."""

import uuid

from fastapi import APIRouter, status

from app.api.deps import AppSettings, CurrentTenant, DbSession, Pagination
from app.models import CommunityStatus
from app.schemas.community import (
    CommunityCreate,
    CommunityOut,
    CommunityUpdate,
    ReplyCreate,
    ReplyOut,
    ReplyUpdate,
    ThreadCreate,
    ThreadDetail,
    ThreadModeration,
    ThreadOut,
    ThreadUpdate,
)
from app.services import community as service

router = APIRouter(prefix="/community", tags=["community"])


@router.get("/communities", response_model=list[CommunityOut])
def list_communities(tenant: CurrentTenant, db: DbSession, include_archived: bool = False):
    return service.list_communities(db, tenant, include_archived)


@router.post("/communities", status_code=status.HTTP_201_CREATED, response_model=CommunityOut)
def create_community(body: CommunityCreate, tenant: CurrentTenant, db: DbSession):
    return service.create_community(db, tenant, body)


@router.get("/communities/{community_id}", response_model=CommunityOut)
def get_community(community_id: uuid.UUID, tenant: CurrentTenant, db: DbSession):
    return service.get_community(db, tenant, community_id)


@router.patch("/communities/{community_id}", response_model=CommunityOut)
def update_community(community_id: uuid.UUID, body: CommunityUpdate, tenant: CurrentTenant, db: DbSession):
    return service.update_community(db, tenant, community_id, body)


def _status_route(action: str, target: CommunityStatus):
    def handler(community_id: uuid.UUID, tenant: CurrentTenant, db: DbSession):
        return service.set_community_status(db, tenant, community_id, target)

    handler.__name__ = f"{action}_community"
    handler.__doc__ = f"{action.capitalize()} the community (moderators)."
    router.post(f"/communities/{{community_id}}/{action}", response_model=CommunityOut)(handler)


for _action, _target in (("lock", CommunityStatus.locked), ("unlock", CommunityStatus.active),
                         ("archive", CommunityStatus.archived), ("restore", CommunityStatus.active)):
    _status_route(_action, _target)


@router.get("/communities/{community_id}/threads", response_model=list[ThreadOut])
def list_threads(community_id: uuid.UUID, tenant: CurrentTenant, db: DbSession, page: Pagination, include_archived: bool = False):
    return service.list_threads(db, tenant, community_id, include_archived, limit=page.limit, offset=page.offset)


@router.post("/communities/{community_id}/threads", status_code=status.HTTP_201_CREATED, response_model=ThreadDetail)
def create_thread(community_id: uuid.UUID, body: ThreadCreate, tenant: CurrentTenant, db: DbSession, settings: AppSettings):
    return service.create_thread(db, settings, tenant, community_id, body.title, body.body)


@router.get("/threads/{thread_id}", response_model=ThreadDetail)
def get_thread(thread_id: uuid.UUID, tenant: CurrentTenant, db: DbSession):
    return service.get_thread(db, tenant, thread_id)


@router.patch("/threads/{thread_id}", response_model=ThreadDetail)
def edit_thread(thread_id: uuid.UUID, body: ThreadUpdate, tenant: CurrentTenant, db: DbSession):
    return service.edit_thread(db, tenant, thread_id, body)


@router.post("/threads/{thread_id}/moderate", response_model=ThreadDetail)
def moderate_thread(thread_id: uuid.UUID, body: ThreadModeration, tenant: CurrentTenant, db: DbSession):
    return service.moderate_thread(db, tenant, thread_id, body.action)


@router.post("/threads/{thread_id}/remove", response_model=ThreadDetail)
def remove_thread(thread_id: uuid.UUID, tenant: CurrentTenant, db: DbSession):
    return service.remove_thread(db, tenant, thread_id)


@router.post("/threads/{thread_id}/replies", status_code=status.HTTP_201_CREATED, response_model=ReplyOut)
def create_reply(thread_id: uuid.UUID, body: ReplyCreate, tenant: CurrentTenant, db: DbSession, settings: AppSettings):
    return service.create_reply(db, settings, tenant, thread_id, body.body)


@router.patch("/replies/{reply_id}", response_model=ReplyOut)
def edit_reply(reply_id: uuid.UUID, body: ReplyUpdate, tenant: CurrentTenant, db: DbSession):
    return service.edit_reply(db, tenant, reply_id, body.body)


@router.post("/replies/{reply_id}/remove", response_model=ReplyOut)
def remove_reply(reply_id: uuid.UUID, tenant: CurrentTenant, db: DbSession):
    return service.remove_reply(db, tenant, reply_id)
