
"""HTTP API contract (camelCase on the wire, EGP internally and externally)."""

from datetime import datetime

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    field_validator,
)
from pydantic.alias_generators import to_camel

from app.core.config import settings
from app.models.conversation import RequestStatus


class CamelModel(BaseModel):
    model_config = ConfigDict(
        alias_generator=to_camel,
        populate_by_name=True,
        serialize_by_alias=True,
        use_enum_values=True,
    )


# ---------------------------------------------------------------- requests

class ChatRequest(CamelModel):
    message: str = Field(
        min_length=1,
        max_length=settings.MAX_MESSAGE_CHARS,
        description="Customer message",
    )

    # Optional only because the first message creates a new conversation.
    conversation_id: str | None = Field(
        default=None,
        max_length=100,
    )

    # Required: supplied by the MAIN BACKEND after authenticating the user.
    # The AI service never receives or trusts the Flutter token itself.
    user_id: str = Field(
        min_length=1,
        max_length=100,
    )

    @field_validator("user_id", mode="before")
    @classmethod
    def validate_user_id(cls, value):
        if not isinstance(value, str):
            raise ValueError("user_id must be a non-empty string")

        value = value.strip()

        if not value:
            raise ValueError("user_id must not be empty")

        return value


class StatusUpdateRequest(CamelModel):
    status: RequestStatus

    # Required: the main backend must identify the owner
    # when sending a status callback.
    user_id: str = Field(
        min_length=1,
        max_length=100,
    )

    @field_validator("user_id", mode="before")
    @classmethod
    def validate_user_id(cls, value):
        if not isinstance(value, str):
            raise ValueError("user_id must be a non-empty string")

        value = value.strip()

        if not value:
            raise ValueError("user_id must not be empty")

        return value


# --------------------------------------------------------------- responses

class ServiceData(CamelModel):
    service_name: str | None = None
    category_id: str | None = None
    category_name: str | None = None

    address: str | None = None
    description: str | None = None

    # Indicative estimate in EGP.
    min_price: float | None = None
    max_price: float | None = None

    currency: str = "EGP"


class RequestPayload(CamelModel):
    """
    Business payload for the request:ready event.

    All price values are EGP, never piastres.
    """

    service_name: str
    category_id: str
    title: str
    address: str
    description: str

    min_price: float | None = None
    max_price: float | None = None

    currency: str = "EGP"


class PricingInfo(CamelModel):
    """Deterministic pricing result and its provenance."""

    status: str
    confidence: str

    has_estimate: bool = False

    min_egp: float | None = None
    max_egp: float | None = None
    currency: str = "EGP"

    service_key: str | None = None
    service_name: str | None = None
    category_key: str | None = None

    unit: str | None = None
    quantity: float | None = None
    selected_variant: str | None = None

    inspection_required: bool = False

    source_ref: str | None = None
    source_date_context: str | None = None
    evidence_class: str | None = None
    geographic_scope: str | None = None
    price_validity: str | None = None
    record_origin: str | None = None

    price_type: str | None = None
    materials_included: bool = False
    spare_parts_included: bool = False

    required_clarifications: str | None = None
    scope_note: str | None = None

    stale: bool = False
    missing_inputs: list[str] = Field(default_factory=list)
    assumptions: list[str] = Field(default_factory=list)

    is_estimate_only: bool = True


class BudgetInfo(CamelModel):
    """Customer budget, kept separate from the estimated service price."""

    min_egp: float | None = None
    max_egp: float | None = None
    currency: str = "EGP"

    # below_estimate | overlaps_estimate | above_estimate
    # | no_estimate | no_budget
    comparison: str = "no_budget"


class ChatResponse(CamelModel):
    reply: str

    conversation_id: str
    message_id: str
    created_at: datetime

    status: RequestStatus

    service_data: ServiceData
    missing_fields: list[str] = Field(default_factory=list)

    request_ready: bool = False

    # True only the FIRST time a given payload version becomes ready.
    # The backend must emit request:ready only when this is true.
    emit_ready_event: bool = False

    idempotency_key: str | None = None
    request_payload: RequestPayload | None = None

    pricing: PricingInfo | None = None
    budget: BudgetInfo | None = None

    needs_service_choice: bool = False
    service_options: list[str] = Field(default_factory=list)


class ConversationMessage(CamelModel):
    message_id: str
    role: str
    content: str
    created_at: datetime


class ConversationSnapshot(CamelModel):
    conversation_id: str
    status: RequestStatus
    version: int

    service_data: ServiceData
    missing_fields: list[str] = Field(default_factory=list)

    request_ready: bool = False
    idempotency_key: str | None = None
    request_payload: RequestPayload | None = None

    pricing: PricingInfo | None = None
    budget: BudgetInfo | None = None

    messages: list[ConversationMessage] = Field(default_factory=list)

    created_at: datetime
    updated_at: datetime
