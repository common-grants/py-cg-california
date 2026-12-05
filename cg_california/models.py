"""Pydantic source and custom-field models for the California plugin."""

from __future__ import annotations

from typing import Any

from common_grants_sdk.extensions import CustomField, CustomFieldSet
from pydantic import BaseModel, ConfigDict, Field


class CaliforniaGrant(BaseModel):
    """Public California Grants Portal record.

    The portal may add fields over time, so extras are retained and carried in
    ``caSourceRecord`` rather than silently discarded.
    """

    model_config = ConfigDict(extra="allow", populate_by_name=True)

    portal_id: int | str = Field(alias="PortalID")
    title: str | None = Field(default=None, alias="Title")
    description: str | None = Field(default=None, alias="Description")
    purpose: str | None = Field(default=None, alias="Purpose")
    status: str | None = Field(default=None, alias="Status")
    last_updated: str = Field(alias="LastUpdated")
    agency_department: str | None = Field(default=None, alias="AgencyDept")
    categories: str | None = Field(default=None, alias="Categories")
    grant_url: str | None = Field(default=None, alias="GrantURL")


class AgencyValue(BaseModel):
    code: str | None = None
    name: str | None = None
    parentName: str | None = None
    parentCode: str | None = None


class CaliforniaOpportunityFields(CustomFieldSet):
    ca_portal_id: CustomField[str] | None = Field(
        default=None, description="California Grants Portal record identifier"
    )
    ca_source_record: CustomField[dict[str, Any]] | None = Field(
        default=None,
        description="Complete public source record retained for lossless round trips",
    )
    agency: CustomField[AgencyValue] | None = Field(
        default=None, description="Issuing California agency department"
    )
    ca_categories: CustomField[list[str]] | None = Field(
        default=None, description="California Grants Portal category labels"
    )
