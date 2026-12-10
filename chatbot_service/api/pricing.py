
"""Manual pricing API. Protected by x-api-key."""

import logging
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException, Request

from app.core.security import verify_ai_api_key
from app.models.pricing import (
    PricingEstimateRequest,
    PricingEstimateResponse,
)
from app.services.categories_service import (
    CategoriesService,
    CategoriesUnavailableError,
)
from app.services.pricing.catalog import category_names_from_backend
from app.services.pricing.engine import PricingEngine


logger = logging.getLogger(__name__)

router = APIRouter(
    prefix="/pricing",
    tags=["Pricing"],
    dependencies=[Depends(verify_ai_api_key)],
)


def get_pricing_engine(request: Request) -> PricingEngine:
    pricing = getattr(request.app.state.container, "pricing", None)

    if pricing is None:
        raise HTTPException(
            status_code=503,
            detail={
                "code": "PRICING_UNAVAILABLE",
                "message": "Pricing engine is not initialized.",
            },
        )

    return pricing


def get_categories_service(request: Request) -> CategoriesService:
    return request.app.state.container.categories


def _as_float(value: Decimal | None) -> float | None:
    if value is None:
        return None
    return float(value)


def _normalize_category_name(value: str) -> str:
    return " ".join(value.strip().casefold().split())


def _build_response(
    result,
    category_id: str,
) -> PricingEstimateResponse:
    return PricingEstimateResponse(
        status=result.status.value,
        currency="EGP",
        has_estimate=result.has_estimate,
        min_egp=_as_float(result.min_egp),
        max_egp=_as_float(result.max_egp),
        service_key=result.service_key,
        service_name=result.service_name,
        category_id=category_id,
        category_key=result.category_key,
        unit=result.unit,
        quantity=_as_float(result.quantity),
        selected_variant=result.selected_variant,
        confidence=result.confidence.value,
        inspection_required=result.inspection_required,
        source_ref=result.source_ref,
        source_date_context=result.source_date_context,
        evidence_class=result.evidence_class,
        geographic_scope=result.geographic_scope,
        price_validity=result.price_validity,
        record_origin=result.record_origin,
        price_type=result.price_type,
        materials_included=result.materials_included,
        spare_parts_included=result.spare_parts_included,
        required_clarifications=result.required_clarifications,
        scope_note=result.scope_note,
        missing_inputs=result.missing_inputs,
        assumptions=result.assumptions,
        is_estimate_only=True,
    )


@router.post(
    "/estimate",
    response_model=PricingEstimateResponse,
)
async def estimate_manual_request(
    body: PricingEstimateRequest,
    pricing: PricingEngine = Depends(get_pricing_engine),
    categories_service: CategoriesService = Depends(
        get_categories_service
    ),
):
    """
    Estimate a manually created service request.

    This endpoint does not call Gemini.
    It uses the same pricing catalog and engine as the chatbot.
    """

    # 1. Get authoritative categories from the main backend.
    try:
        backend_categories = await categories_service.get()

    except CategoriesUnavailableError:
        raise HTTPException(
            status_code=503,
            detail={
                "code": "CATEGORIES_UNAVAILABLE",
                "message": "تعذر التحقق من التصنيف حاليًا. حاول مرة أخرى.",
            },
        )

    # 2. Validate the submitted category ID against the backend.
    selected_category = next(
        (
            category
            for category in backend_categories
            if str(category.get("id", category.get("_id", "")))
            == body.category_id
        ),
        None,
    )

    if selected_category is None:
        raise HTTPException(
            status_code=422,
            detail={
                "code": "INVALID_CATEGORY",
                "message": "The selected category does not exist.",
            },
        )

    # 3. Find the requested service in the pricing catalog.
    service = pricing.catalog.get_service(body.service_key)

    if service is None:
        raise HTTPException(
            status_code=422,
            detail={
                "code": "UNKNOWN_PRICING_SERVICE",
                "message": "The selected service is not in the pricing catalog.",
            },
        )

    # 4. Compare the catalog category NAME with the backend category NAME.
    # The catalog stores values such as "Plumbing", not MongoDB ObjectIds.
    category_names = category_names_from_backend(selected_category)

    if not category_names:
        logger.error(
            "Backend category has no recognized name fields: category_id=%s",
            body.category_id,
        )
        raise HTTPException(
            status_code=503,
            detail={
                "code": "INVALID_CATEGORY_DATA",
                "message": "The backend category data is incomplete.",
            },
        )

    backend_names_normalized = {
        _normalize_category_name(name)
        for name in category_names
        if isinstance(name, str) and name.strip()
    }

    catalog_category = _normalize_category_name(
        str(service.category_key)
    )

    if catalog_category not in backend_names_normalized:
        raise HTTPException(
            status_code=422,
            detail={
                "code": "SERVICE_CATEGORY_MISMATCH",
                "message": "The selected service does not belong to this category.",
            },
        )

    # 5. Calculate the estimate using the shared deterministic pricing engine.
    try:
        result = pricing.estimate(
            backend_category_names=category_names,
            service_key=body.service_key,
            quantity=body.quantity,
            complexity=body.complexity,
        )

    except Exception:
        logger.exception(
            "Manual pricing estimate failed: service_key=%s",
            body.service_key,
        )
        raise HTTPException(
            status_code=500,
            detail={
                "code": "PRICING_ERROR",
                "message": "An error occurred while calculating the estimate.",
            },
        )

    return _build_response(result, body.category_id)
