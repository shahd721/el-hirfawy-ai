
"""Request and response models for manual pricing estimates."""

import math
from typing import Any

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    field_validator,
)


def to_camel(value: str) -> str:
    parts = value.split("_")
    return parts[0] + "".join(
        part.capitalize() for part in parts[1:]
    )


class PricingAPIModel(BaseModel):
    model_config = ConfigDict(
        alias_generator=to_camel,
        populate_by_name=True,
        extra="forbid",
    )


class PricingEstimateRequest(PricingAPIModel):
    category_id: str = Field(min_length=1, max_length=128)
    service_key: str = Field(min_length=1, max_length=128)
    quantity: float | None = None
    complexity: str | None = Field(default=None, max_length=100)

    @field_validator("category_id", "service_key")
    @classmethod
    def validate_required_strings(cls, value: str) -> str:
        value = value.strip()

        if not value:
            raise ValueError("This field cannot be empty")

        return value

    @field_validator("quantity", mode="before")
    @classmethod
    def validate_quantity(cls, value: Any):
        if isinstance(value, bool):
            raise ValueError("quantity must be a number")
        return value

    @field_validator("quantity")
    @classmethod
    def validate_finite_quantity(
        cls,
        value: float | None,
    ) -> float | None:
        if value is not None and not math.isfinite(value):
            raise ValueError("quantity must be finite")

        return value

    @field_validator("complexity")
    @classmethod
    def normalize_complexity(
        cls,
        value: str | None,
    ) -> str | None:
        if value is None:
            return None

        value = value.strip()
        return value or None


class PricingEstimateResponse(PricingAPIModel):
    status: str
    currency: str = "EGP"

    has_estimate: bool = False
    min_egp: float | None = None
    max_egp: float | None = None

    service_key: str | None = None
    service_name: str | None = None
    category_id: str | None = None
    category_key: str | None = None

    unit: str | None = None
    quantity: float | None = None
    selected_variant: str | None = None

    confidence: str | None = None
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

    missing_inputs: list[str] = Field(default_factory=list)
    assumptions: list[str] = Field(default_factory=list)

    is_estimate_only: bool = True
