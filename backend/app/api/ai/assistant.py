import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Response, status

from app.ai import assistant, conversations
from app.ai.providers import get_provider
from app.ai.providers.base import LLMProvider
from app.api.deps import AppSettings, CurrentTenant, DbSession, Pagination
from app.models import AIMessage
from app.schemas.ai import AIStatus, ConversationCreate, ConversationDetail, ConversationOut, ExchangeOut, MessageCreate, MessageOut

router = APIRouter()
Provider = Annotated[LLMProvider | None, Depends(get_provider)]


def message_out(m: AIMessage) -> MessageOut:
    return MessageOut(id=m.id, position=m.position, role=m.role, content=m.content, sources=getattr(m, "sources", None) or [], created_at=m.created_at)


def conversation_out(c, count: int) -> ConversationOut:
    return ConversationOut(id=c.id, title=c.title, message_count=count, created_at=c.created_at, updated_at=c.updated_at)


@router.get("/status", response_model=AIStatus)
def ai_status(_: CurrentTenant, provider: Provider):
    return AIStatus(available=provider is not None)


@router.get("/conversations", response_model=list[ConversationOut])
def list_conversations(tenant: CurrentTenant, db: DbSession, page: Pagination):
    return [conversation_out(c, n) for c, n in conversations.list_owned(db, tenant, limit=page.limit, offset=page.offset)]


@router.post("/conversations", status_code=status.HTTP_201_CREATED, response_model=ConversationOut)
def create_conversation(body: ConversationCreate, tenant: CurrentTenant, db: DbSession):
    return conversation_out(conversations.create(db, tenant, body.title), 0)


@router.get("/conversations/{conversation_id}", response_model=ConversationDetail)
def get_conversation(conversation_id: uuid.UUID, tenant: CurrentTenant, db: DbSession):
    c = conversations.get_owned(db, tenant, conversation_id)
    msgs = conversations.messages(db, tenant, c)
    return ConversationDetail(**conversation_out(c, len(msgs)).model_dump(), messages=[message_out(m) for m in msgs])


@router.delete("/conversations/{conversation_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_conversation(conversation_id: uuid.UUID, tenant: CurrentTenant, db: DbSession):
    conversations.delete_owned(db, tenant, conversation_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/conversations/{conversation_id}/messages", response_model=ExchangeOut)
def send_message(conversation_id: uuid.UUID, body: MessageCreate, tenant: CurrentTenant, db: DbSession, settings: AppSettings, provider: Provider):
    """Ask the assistant. Returns the stored question and answer; on any
    provider failure nothing is stored and an error is returned."""
    exchange = assistant.send_message(db, settings, provider, tenant, conversation_id, body.content, body.style)
    c = conversations.get_owned(db, tenant, conversation_id)
    count = len(conversations.messages(db, tenant, c))
    return ExchangeOut(conversation=conversation_out(c, count), user_message=message_out(exchange.user_message), assistant_message=message_out(exchange.assistant_message))
