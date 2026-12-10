
from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal, ROUND_HALF_UP
from enum import Enum
from typing import Any

from app.services.pricing.catalog import (
    PricingCatalog,
    PricingService,
    PricingVariant,
)
from app.services.pricing.money import to_egp


class PricingStatus(str, Enum):
    OK = "OK"
    NEEDS_INFO = "NEEDS_INFO"
    NO_PRICING_DATA = "NO_PRICING_DATA"
    INSPECTION_REQUIRED = "INSPECTION_REQUIRED"


class PricingConfidence(str, Enum):
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"
    INDICATIVE = "indicative"


@dataclass
class PricingResult:
    status: PricingStatus

    min_egp: Decimal | None = None
    max_egp: Decimal | None = None

    confidence: PricingConfidence = PricingConfidence.LOW
    assumptions: list[str] = field(default_factory=list)
    missing_inputs: list[str] = field(default_factory=list)

    service_key: str | None = None
    service_name: str | None = None
    category_key: str | None = None
    unit: str | None = None
    quantity: Decimal | None = None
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

    @property
    def has_estimate(self) -> bool:
        """
        Inspection-required records may still contain an indicative range.
        The inspection warning must not hide an available estimate.
        """
        return (
            self.min_egp is not None
            and self.max_egp is not None
            and self.status in {
                PricingStatus.OK,
                PricingStatus.INSPECTION_REQUIRED,
            }
        )

    @property
    def price_range(self) -> tuple[Decimal, Decimal] | None:
        if not self.has_estimate:
            return None

        return self.min_egp, self.max_egp


class PricingEngine:
    """
    Deterministic pricing engine for El Hirfawy.

    - All prices are Egyptian Pounds (EGP).
    - Gemini never calculates or invents prices.
    - The catalog is the only pricing source.
    - Inspection-required records can return indicative ranges
      together with an explicit inspection warning.
    """

    AREA_UNITS = {
        "متر مربع",
        "متر طولي",
        "متر",
    }

    COMPLEXITY_VARIANTS = {
        "low": "اقتصادي / سهل",
        "easy": "اقتصادي / سهل",
        "simple": "اقتصادي / سهل",

        "normal": "عادي",
        "medium": "متوسط التعقيد",
        "moderate": "متوسط التعقيد",

        "high": "صعب / وصول محدود",
        "hard": "صعب / وصول محدود",
        "complex": "صعب / وصول محدود",

        "expanded": "موسع / أكثر من بند",
        "multiple": "موسع / أكثر من بند",
    }

    def __init__(self, catalog: PricingCatalog):
        self.catalog = catalog

    @staticmethod
    def _normalize(value: Any) -> str:
        return " ".join(
            str(value or "").strip().lower().split()
        )

    def _category_matches(
        self,
        service: PricingService,
        backend_category_names: list[str] | None,
    ) -> bool:
        """
        Verify that a pricing service belongs to a category
        received from the main backend.

        Fail closed:
        - Reject if backend categories are missing.
        - Reject if no valid category names are available.
        - Accept only an exact normalized match against
          the English or Arabic catalog category name.
        """

        if not backend_category_names:
            return False

        accepted = {
            self._normalize(name)
            for name in backend_category_names
            if name and self._normalize(name)
        }

        if not accepted:
            return False

        service_category = self._normalize(service.category_key)
        service_ar = self._normalize(service.category_ar)

        return (
            service_category in accepted
            or service_ar in accepted
        )

    def _select_variant(
        self,
        service: PricingService,
        complexity: str | None,
    ) -> tuple[PricingVariant | None, list[str]]:
        """
        Select a pricing variant without silently changing
        an explicitly requested complexity.

        Rules:
        - Missing complexity may use the ordinary variant.
        - Explicit complexity must match an available variant.
        - Unknown complexity must request clarification.
        - A known complexity with no available variant must
          request clarification instead of falling back.
        """

        normalized = self._normalize(complexity)

        # No complexity was supplied: ordinary is an allowed default.
        if not normalized:
            ordinary = next(
                (
                    variant
                    for variant in service.variants
                    if self._normalize(variant.scope_variant)
                    == self._normalize("عادي")
                ),
                None,
            )

            if ordinary:
                return ordinary, [
                    "complexity_not_confirmed_used_ordinary_scenario"
                ]

            return None, [
                "complexity_required_to_select_pricing_scenario"
            ]

        # First, translate recognized English complexity labels
        # into the corresponding catalog scenario.
        target = self.COMPLEXITY_VARIANTS.get(normalized)

        if target is not None:
            normalized_target = self._normalize(target)

            selected = next(
                (
                    variant
                    for variant in service.variants
                    if self._normalize(variant.scope_variant)
                    == normalized_target
                ),
                None,
            )

            if selected:
                return selected, []

            # The requested scenario is known, but this service
            # does not have a matching pricing variant.
            return None, [
                "requested_complexity_variant_not_available"
            ]

        # Allow an exact catalog scenario label, normalized
        # for whitespace and case differences.
        selected = next(
            (
                variant
                for variant in service.variants
                if self._normalize(variant.scope_variant)
                == normalized
            ),
            None,
        )

        if selected:
            return selected, []

        # An explicit but unknown complexity must never fall back
        # to the ordinary scenario.
        return None, [
            "unsupported_complexity_requires_clarification"
        ]

    @staticmethod
    def _confidence(
        variant: PricingVariant,
    ) -> PricingConfidence:
        confidence = variant.confidence.lower()
        evidence = variant.evidence_class.lower()

        if confidence == "high":
            return PricingConfidence.HIGH

        if confidence == "medium" and evidence == "published_range":
            return PricingConfidence.MEDIUM

        if confidence == "medium":
            return PricingConfidence.LOW

        return PricingConfidence.LOW

    @staticmethod
    def _build_common_result_data(
        service: PricingService,
        variant: PricingVariant,
        quantity: Decimal,
        confidence: PricingConfidence,
        assumptions: list[str],
    ) -> dict[str, Any]:
        return {
            "service_key": service.key,
            "service_name": service.name_ar,
            "category_key": service.category_key,
            "unit": service.unit,
            "quantity": quantity,
            "selected_variant": variant.scope_variant,
            "confidence": confidence,
            "inspection_required": variant.inspection_required,
            "source_ref": variant.source_ref,
            "source_date_context": variant.source_date_context,
            "evidence_class": variant.evidence_class,
            "geographic_scope": variant.geographic_scope,
            "price_validity": variant.price_validity,
            "record_origin": variant.record_origin,
            "price_type": variant.price_type,
            "materials_included": variant.materials_included,
            "spare_parts_included": variant.spare_parts_included,
            "required_clarifications": variant.required_clarifications,
            "scope_note": variant.scope_note,
            "assumptions": assumptions,
        }

    def estimate(
        self,
        backend_category_names: list[str] | None,
        service_key: str | None,
        quantity: Any = None,
        complexity: str | None = None,
        today: Any = None,
    ) -> PricingResult:
        del today

        service = self.catalog.get_service(service_key)

        if service is None:
            return PricingResult(
                status=PricingStatus.NO_PRICING_DATA,
                assumptions=[
                    "service_not_found_in_pricing_catalog"
                ],
            )

        # Validate category against categories received from backend.
        if not self._category_matches(
            service,
            backend_category_names,
        ):
            return PricingResult(
                status=PricingStatus.NO_PRICING_DATA,
                service_key=service.key,
                service_name=service.name_ar,
                category_key=service.category_key,
                assumptions=[
                    "service_category_does_not_match_backend_category"
                ],
            )

        variant, assumptions = self._select_variant(
            service,
            complexity,
        )

        if variant is None:
            return PricingResult(
                status=PricingStatus.NEEDS_INFO,
                service_key=service.key,
                service_name=service.name_ar,
                category_key=service.category_key,
                unit=service.unit,
                missing_inputs=["complexity"],
                assumptions=assumptions,
            )

        # Convert the supplied quantity to Decimal.
        quantity_value = to_egp(quantity)

        # Supplied but invalid quantity must not be treated as missing.
        if quantity is not None and quantity_value is None:
            return PricingResult(
                status=PricingStatus.NEEDS_INFO,
                service_key=service.key,
                service_name=service.name_ar,
                category_key=service.category_key,
                unit=service.unit,
                selected_variant=variant.scope_variant,
                confidence=self._confidence(variant),
                missing_inputs=["valid_quantity"],
                assumptions=assumptions,
                required_clarifications=variant.required_clarifications,
            )

        # Area-based services require an explicit quantity.
        if (
            service.unit in self.AREA_UNITS
            and quantity_value is None
        ):
            return PricingResult(
                status=PricingStatus.NEEDS_INFO,
                service_key=service.key,
                service_name=service.name_ar,
                category_key=service.category_key,
                unit=service.unit,
                selected_variant=variant.scope_variant,
                confidence=self._confidence(variant),
                missing_inputs=["quantity"],
                assumptions=assumptions,
                required_clarifications=variant.required_clarifications,
            )

        # Non-area services may default to one unit.
        if quantity_value is None:
            quantity_value = Decimal("1")
            assumptions.append(
                "quantity_defaulted_to_one_unit"
            )

        # Reject zero, negative, and excessively large quantities.
        if (
            quantity_value <= Decimal("0")
            or quantity_value > Decimal("5000")
        ):
            return PricingResult(
                status=PricingStatus.NEEDS_INFO,
                service_key=service.key,
                service_name=service.name_ar,
                category_key=service.category_key,
                unit=service.unit,
                selected_variant=variant.scope_variant,
                confidence=self._confidence(variant),
                missing_inputs=["valid_quantity"],
                assumptions=assumptions,
                required_clarifications=variant.required_clarifications,
            )

        minimum_unit_price = to_egp(variant.min_price_egp)
        maximum_unit_price = to_egp(variant.max_price_egp)

        if (
            minimum_unit_price is None
            or maximum_unit_price is None
        ):
            return PricingResult(
                status=PricingStatus.NO_PRICING_DATA,
                service_key=service.key,
                service_name=service.name_ar,
                category_key=service.category_key,
                assumptions=[
                    "invalid_price_values_in_catalog"
                ],
            )

        minimum = (
            minimum_unit_price * quantity_value
        ).quantize(
            Decimal("0.01"),
            rounding=ROUND_HALF_UP,
        )

        maximum = (
            maximum_unit_price * quantity_value
        ).quantize(
            Decimal("0.01"),
            rounding=ROUND_HALF_UP,
        )

        common = self._build_common_result_data(
            service=service,
            variant=variant,
            quantity=quantity_value,
            confidence=self._confidence(variant),
            assumptions=assumptions,
        )

        if variant.inspection_required:
            return PricingResult(
                status=PricingStatus.INSPECTION_REQUIRED,
                min_egp=minimum,
                max_egp=maximum,
                **common,
            )

        return PricingResult(
            status=PricingStatus.OK,
            min_egp=minimum,
            max_egp=maximum,
            **common,
        )
