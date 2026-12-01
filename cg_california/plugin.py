"""CommonGrants Python SDK registration for the California plugin."""

from __future__ import annotations

from common_grants_sdk import PluginSchemas, define_plugin, schema
from common_grants_sdk.extensions import (
    PluginMeta,
    PluginRoutes,
    ResourceRoutes,
    TransformError,
    TransformResult,
    validate_into,
)
from common_grants_sdk.schemas.pydantic.filters.opportunity import OpportunityFilters, StringArray
from common_grants_sdk.schemas.pydantic.models import OpportunityBase
from pydantic import ValidationError

from .core import from_common_dict, to_common_dict
from .models import CaliforniaGrant, CaliforniaOpportunityFields


class CaliforniaSearchFilters(OpportunityFilters, total=False):
    agency: StringArray
    categories: StringArray
    applicantType: StringArray


def _failure(data, exc: Exception) -> TransformResult:
    """Return failures in ``errors`` (the SDK contract) rather than raising."""
    if isinstance(exc, ValidationError):
        errors = [
            TransformError(e["msg"], path=".".join(str(loc) for loc in e["loc"]))
            for e in exc.errors()
        ]
    else:
        errors = [TransformError(str(exc), path="source")]
    return TransformResult(result=data, errors=errors)


def to_common(native):
    try:
        if not isinstance(native, dict):
            native = native.model_dump(by_alias=True, exclude_none=False)
        source = CaliforniaGrant.model_validate(native)
        common = to_common_dict(source.model_dump(by_alias=True, exclude_none=False))
    except (ValidationError, ValueError) as exc:
        return _failure(native, exc)
    return validate_into(OpportunityBase[CaliforniaOpportunityFields], common)


def from_common(common):
    try:
        if not isinstance(common, dict):
            common = common.model_dump(by_alias=True, exclude_none=False, mode="json")
        source = from_common_dict(common)
    except (ValidationError, ValueError) as exc:
        return _failure(common, exc)
    return validate_into(CaliforniaGrant, source)


ca_grants = define_plugin(
    PluginSchemas(
        Opportunity=schema(
            source_schema=CaliforniaGrant,
            common_schema=OpportunityBase[CaliforniaOpportunityFields],
            to_common=to_common,
            from_common=from_common,
        )
    ),
    routes=PluginRoutes(opportunities=ResourceRoutes(search=CaliforniaSearchFilters)),
    meta=PluginMeta(
        name="ca-grants",
        source_system="California Grants Portal",
        capabilities=["customFields", "transforms", "customFilters"],
    ),
)

__all__ = ["CaliforniaSearchFilters", "ca_grants"]
