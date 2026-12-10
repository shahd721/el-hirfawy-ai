
"""Chat API with separate AI and backend callback authentication."""

import logging

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import JSONResponse

from app.core.security import (
    verify_ai_api_key,
    verify_backend_callback_key,
)
from app.llm.base import LLMError
from app.models.chat import (
    ChatRequest,
    ChatResponse,
    ConversationMessage,
    ConversationSnapshot,
    StatusUpdateRequest,
)
from app.models.conversation import RequestStatus
from app.services.categories_service import CategoriesUnavailableError
from app.services.chat_service import (
    ChatService,
    ConfirmedConversationError,
    ConversationNotFoundError,
    ConversationOwnershipError,
    InvalidStatusTransitionError,
    to_budget_info,
    to_pricing_info,
    to_service_data,
)
from app.services.rate_limiter import RateLimitExceeded


router = APIRouter()

logger = logging.getLogger(__name__)


def get_chat_service(request: Request) -> ChatService:
    return request.app.state.container.chat_service


def _error(
    status: int,
    code: str,
    message: str,
    headers: dict | None = None,
) -> HTTPException:
    return HTTPException(
        status_code=status,
        detail={
            "code": code,
            "message": message,
        },
        headers=headers,
    )


def _status_value(status: RequestStatus | str) -> str:
    """Return the serialized enum value safely."""
    return status.value if isinstance(status, RequestStatus) else str(status)


# =====================================================================
# CHAT
# =====================================================================

@router.post(
    "/chat",
    response_model=ChatResponse,
    dependencies=[Depends(verify_ai_api_key)],
)
async def chat(
    request: ChatRequest,
    service: ChatService = Depends(get_chat_service),
):
    """Process one customer message."""

    try:
        outcome = await service.handle_message(
            message=request.message,
            conversation_id=request.conversation_id,
            user_id=request.user_id,
        )

    except RateLimitExceeded as exc:
        raise _error(
            429,
            "RATE_LIMITED",
            "Too many messages. Please slow down.",
            {"Retry-After": str(exc.retry_after)},
        )

    except ConversationOwnershipError:
        raise _error(
            403,
            "CONVERSATION_FORBIDDEN",
            "This conversation belongs to another user.",
        )

    except ConfirmedConversationError:
        raise _error(
            409,
            "REQUEST_ALREADY_CONFIRMED",
            "الطلب تم تأكيده بالفعل وفي انتظار تسجيله. لا يمكن تعديله حاليًا.",
        )

    except CategoriesUnavailableError:
        raise _error(
            503,
            "CATEGORIES_UNAVAILABLE",
            "الخدمة مش متاحة دلوقتي، جرب كمان شوية.",
        )

    except LLMError:
        raise _error(
            503,
            "AI_UNAVAILABLE",
            "المساعد مش متاح دلوقتي، جرب كمان شوية.",
        )

    except Exception:
        logger.exception("Chat processing failed")

        raise _error(
            500,
            "INTERNAL_ERROR",
            "An error occurred while processing your message.",
        )

    state = outcome.state
    pricing = outcome.pricing

    return ChatResponse(
        reply=outcome.reply,
        conversation_id=state.conversation_id,
        message_id=outcome.message_id,
        created_at=outcome.created_at,
        status=state.status,
        service_data=to_service_data(
            state.data,
            pricing,
        ),
        missing_fields=outcome.missing_fields,
        request_ready=outcome.payload is not None,
        emit_ready_event=outcome.emit_ready_event,
        idempotency_key=outcome.idempotency_key,
        request_payload=outcome.payload,
        pricing=to_pricing_info(pricing),
        budget=to_budget_info(
            state.data,
            outcome.budget_comparison,
        ),
        needs_service_choice=state.awaiting_choice,
        service_options=state.service_options,
    )


# =====================================================================
# RESTORE CONVERSATION
# =====================================================================

@router.get(
    "/conversations/{conversation_id}",
    response_model=ConversationSnapshot,
    dependencies=[Depends(verify_ai_api_key)],
)
async def get_conversation(
    conversation_id: str,
    user_id: str = Query(
        ...,
        alias="userId",
        min_length=1,
        max_length=100,
    ),
    limit: int = Query(
        default=50,
        ge=1,
        le=100,
    ),
    service: ChatService = Depends(get_chat_service),
):
    """Restore a conversation after reconnect or app restart."""

    user_id = user_id.strip()

    if not user_id:
        raise _error(
            422,
            "INVALID_USER_ID",
            "userId must not be empty.",
        )

    try:
        snapshot = await service.snapshot(
            conversation_id,
            user_id,
        )

    except ConversationNotFoundError:
        raise _error(
            404,
            "CONVERSATION_NOT_FOUND",
            "Conversation not found.",
        )

    except ConversationOwnershipError:
        raise _error(
            403,
            "CONVERSATION_FORBIDDEN",
            "This conversation belongs to another user.",
        )

    except CategoriesUnavailableError:
        raise _error(
            503,
            "CATEGORIES_UNAVAILABLE",
            "الخدمة مش متاحة دلوقتي، جرب كمان شوية.",
        )

    state = snapshot["state"]
    pricing = snapshot["pricing"]
    payload = snapshot["payload"]

    return ConversationSnapshot(
        conversation_id=state.conversation_id,
        status=state.status,
        version=state.version,
        service_data=to_service_data(
            state.data,
            pricing,
        ),
        missing_fields=snapshot["missing"],
        request_ready=payload is not None,
        idempotency_key=(
            f"{state.conversation_id}:v{state.version}"
            if payload is not None
            else None
        ),
        request_payload=payload,
        pricing=to_pricing_info(pricing),
        budget=to_budget_info(
            state.data,
            snapshot["budget"],
        ),
        messages=[
            ConversationMessage(
                message_id=turn.message_id,
                role=turn.role,
                content=turn.content,
                created_at=turn.created_at,
            )
            for turn in state.history[-limit:]
        ],
        created_at=state.created_at,
        updated_at=state.updated_at,
    )


# =====================================================================
# CONVERSATION STATUS CALLBACK
# =====================================================================

@router.post(
    "/conversations/{conversation_id}/status",
    dependencies=[Depends(verify_backend_callback_key)],
)
async def update_status(
    conversation_id: str,
    body: StatusUpdateRequest,
    service: ChatService = Depends(get_chat_service),
):
    """
    Called by the MAIN BACKEND when:
    - Customer confirms the request.
    - Customer cancels the request.
    - The service request has actually been created.
    """

    try:
        # Convert explicitly because Pydantic may return the enum value
        # as a plain string when use_enum_values=True.
        new_status = RequestStatus(body.status)

        state = await service.update_status(
            conversation_id,
            body.user_id,
            new_status,
        )

    except ConversationNotFoundError:
        raise _error(
            404,
            "CONVERSATION_NOT_FOUND",
            "Conversation not found.",
        )

    except ConversationOwnershipError:
        raise _error(
            403,
            "CONVERSATION_FORBIDDEN",
            "This conversation belongs to another user.",
        )

    except InvalidStatusTransitionError as exc:
        raise _error(
            409,
            "INVALID_STATUS_TRANSITION",
            str(exc),
        )

    return JSONResponse(
        content={
            "conversationId": state.conversation_id,
            "status": _status_value(state.status),
        }
    )
