from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request

from backend.api.deps import get_chat_service, meta
from backend.api.security import limit_chat
from backend.schemas.chat import (
    ChatData, ChatRequest, ConversationDetail, ConversationSummary, DeletedData, RenameRequest,
)
from backend.schemas.common import ApiErrorResponse, ApiResponse
from backend.services.chat_service import ChatService

router = APIRouter(prefix="/chat", tags=["chat"])
Service = Annotated[ChatService, Depends(get_chat_service)]
ERRORS = {404: {"model": ApiErrorResponse}, 422: {"model": ApiErrorResponse}, 503: {"model": ApiErrorResponse}, 504: {"model": ApiErrorResponse}}


@router.post(
    "",
    response_model=ApiResponse[ChatData],
    summary="Ask a question",
    responses=ERRORS,
    dependencies=[Depends(limit_chat)],
)
async def chat(body: ChatRequest, request: Request, service: Service):
    """Ask the local AI model a question about GitHub. The model picks and runs read-only GitHub tools
    and answers from their results. Send `conversation_id` to continue a conversation, omit it to start one.
    A CPU-only model can take minutes, the request ends with 504 after `CHAT_TIMEOUT` seconds."""
    data = await service.send(body.message, body.conversation_id)
    return ApiResponse(data=data, meta=meta(request))


@router.get("/history", response_model=ApiResponse[list[ConversationSummary]], summary="List conversations")
async def history(
    request: Request,
    service: Service,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    offset: Annotated[int, Query(ge=0)] = 0,
):
    """Conversations, most recently active first. `meta.total` is the number of all conversations."""
    items, total = await service.history(limit, offset)
    return ApiResponse(data=items, meta=meta(request, total=total, limit=limit, offset=offset))


@router.get("/{conversation_id}", response_model=ApiResponse[ConversationDetail], summary="One conversation", responses=ERRORS)
async def conversation(conversation_id: UUID, request: Request, service: Service):
    """All messages of a conversation, with the tools that were executed for each answer."""
    return ApiResponse(data=await service.get(conversation_id), meta=meta(request))


@router.patch("/{conversation_id}", response_model=ApiResponse[ConversationSummary], summary="Rename a conversation", responses=ERRORS)
async def rename(conversation_id: UUID, body: RenameRequest, request: Request, service: Service):
    """Change the title of a conversation. The order of the list does not change."""
    return ApiResponse(data=await service.rename(conversation_id, body.title), meta=meta(request))


@router.delete("/{conversation_id}", response_model=ApiResponse[DeletedData], summary="Delete a conversation", responses=ERRORS)
async def delete(conversation_id: UUID, request: Request, service: Service):
    """Delete a conversation with its messages and tool executions. This cannot be undone."""
    await service.delete(conversation_id)
    return ApiResponse(data=DeletedData(id=conversation_id), meta=meta(request))
