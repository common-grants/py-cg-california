"""CommonGrants Python SDK registration for the California plugin."""

from __future__ import annotations

from common_grants_sdk import PluginSchemas, define_plugin, schema
from common_grants_sdk.extensions import PluginMeta, PluginRoutes, ResourceRoutes, validate_into
from common_grants_sdk.schemas.pydantic.filters.opportunity import OpportunityFilters, StringArray
from common_grants_sdk.schemas.pydantic.models import OpportunityBase

from .core import from_common_dict, to_common_dict
from .models import CaliforniaGrant, CaliforniaOpportunityFields


class CaliforniaSearchFilters(OpportunityFilters, total=False):
    agency: StringArray
    categories: StringArray
    applicantType: StringArray


def to_common(native):
    if not isinstance(native, dict):
        native = native.model_dump(by_alias=True, exclude_none=False)
    source = CaliforniaGrant.model_validate(native)
    return validate_into(
        OpportunityBase[CaliforniaOpportunityFields],
        to_common_dict(source.model_dump(by_alias=True, exclude_none=False)),
    )


def from_common(common):
    if not isinstance(common, dict):
        common = common.model_dump(by_alias=True, exclude_none=False)
    return validate_into(CaliforniaGrant, from_common_dict(common))


ca_grants = define_plugin(
    PluginSchemas(
        Opportunity=schema(
            source_schema=CaliforniaGrant,
            common_schema=OpportunityBase[CaliforniaOpportunityFields],
            to_common=to_common,
            from_common=from_common,
        )
    ),
    routes=PluginRoutes(
        opportunities=ResourceRoutes(search=CaliforniaSearchFilters)
    ),
    meta=PluginMeta(
        name="ca-grants",
        source_system="California Grants Portal",
        capabilities=["customFields", "transforms", "customFilters"],
    ),
)

__all__ = ["CaliforniaSearchFilters", "ca_grants"]
