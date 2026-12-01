"""Pure California Grants Portal ↔ CommonGrants mapping helpers.

The SDK-facing plugin validates the returned CommonGrants payload.  Keeping the
mapping pure makes the lossless source-record contract independently testable.
"""

from __future__ import annotations

import html
import re
from collections.abc import Mapping
from copy import deepcopy
from datetime import datetime
from typing import Any
from uuid import NAMESPACE_URL, uuid5

_TAG_RE = re.compile(r"<[^>]*>")
_STATUS_TO_COMMON = {"active": "open", "closed": "closed", "forecasted": "forecasted"}
_STATUS_FROM_COMMON = {"open": "active", "closed": "closed", "forecasted": "forecasted"}


def _text(value: Any) -> str:
    return value.strip() if isinstance(value, str) else ""


def _strip_html(value: Any) -> str:
    text = _text(value)
    return html.unescape(_TAG_RE.sub("", text)).strip() if text else ""


def _iso_timestamp(value: Any) -> str:
    """Normalize a timezone-naive CA timestamp deterministically as UTC."""
    text = _text(value)
    if not text:
        return ""
    candidate = text.replace(" ", "T", 1)
    try:
        parsed = datetime.fromisoformat(candidate)
    except ValueError:
        return ""
    return parsed.replace(tzinfo=None).isoformat(timespec="seconds") + "Z"


def _status_to_common(value: Any) -> dict[str, Any]:
    raw = _text(value)
    normalized = raw.lower()
    mapped = _STATUS_TO_COMMON.get(normalized)
    if mapped:
        return {"value": mapped, "customValue": None, "description": None}
    return {"value": "custom", "customValue": raw or None, "description": None}


def portal_id_to_uuid(portal_id: Any) -> str:
    """Return the same stable identity for a CA portal record on every run."""
    return str(uuid5(NAMESPACE_URL, f"https://www.grants.ca.gov/grants/{portal_id}"))


def to_common_dict(record: Mapping[str, Any]) -> dict[str, Any]:
    """Map one public CA source record into a CommonGrants-shaped dictionary.

    ``caSourceRecord`` preserves the complete source object, including null vs.
    empty-string distinctions and future fields, so the reverse mapping is
    lossless for records that originated from California.
    """
    raw = deepcopy(dict(record))
    if "PortalID" not in raw:
        raise ValueError("PortalID is required")

    last_modified = _iso_timestamp(raw.get("LastUpdated"))
    if not last_modified:
        raise ValueError("LastUpdated must be a CA/ISO datetime")

    description = _strip_html(raw.get("Description")) or _strip_html(raw.get("Purpose"))
    grant_url = _text(raw.get("GrantURL"))
    source = grant_url if grant_url.startswith(("https://", "http://")) else None

    custom_fields: dict[str, Any] = {
        "caPortalId": {
            "name": "caPortalId",
            "fieldType": "string",
            "value": str(raw["PortalID"]),
        },
        "caSourceRecord": {
            "name": "caSourceRecord",
            "fieldType": "object",
            "value": raw,
        },
    }
    agency = _text(raw.get("AgencyDept"))
    if agency:
        custom_fields["agency"] = {
            "name": "agency",
            "fieldType": "object",
            "value": {"code": None, "name": agency, "parentName": None, "parentCode": None},
        }
    categories = [part.strip() for part in _text(raw.get("Categories")).split(";") if part.strip()]
    if categories:
        custom_fields["caCategories"] = {
            "name": "caCategories",
            "fieldType": "array",
            "value": categories,
        }

    return {
        "id": portal_id_to_uuid(raw["PortalID"]),
        "title": _text(raw.get("Title")),
        "description": description,
        "status": _status_to_common(raw.get("Status")),
        "source": source,
        "customFields": custom_fields,
        "createdAt": last_modified,
        "lastModifiedAt": last_modified,
    }


def from_common_dict(opportunity: Mapping[str, Any]) -> dict[str, Any]:
    """Recover a CA record, rejecting inputs without lossless provenance."""
    custom_fields = opportunity.get("customFields")
    if not isinstance(custom_fields, Mapping):
        raise ValueError("customFields.caSourceRecord is required for lossless reverse conversion")
    source_field = custom_fields.get("caSourceRecord")
    if not isinstance(source_field, Mapping) or not isinstance(source_field.get("value"), Mapping):
        raise ValueError("customFields.caSourceRecord is required for lossless reverse conversion")

    raw = deepcopy(dict(source_field["value"]))
    # Preserve the byte-for-byte public record when the CommonGrants core value
    # still equals the normalized projection.  Only write back fields a
    # consumer actually changed; this keeps NBSPs and source HTML lossless.
    title = _text(opportunity.get("title"))
    if title != _text(raw.get("Title")):
        raw["Title"] = title
    description = _text(opportunity.get("description"))
    projected_description = _strip_html(raw.get("Description")) or _strip_html(raw.get("Purpose"))
    if description != projected_description:
        raw["Description"] = description
    status = opportunity.get("status")
    if isinstance(status, Mapping):
        value = _text(status.get("value"))
        if value == "custom":
            replacement = _text(status.get("customValue"))
        else:
            replacement = _STATUS_FROM_COMMON.get(value)
        if replacement is not None and _status_to_common(raw.get("Status")) != dict(status):
            raw["Status"] = replacement
    source = opportunity.get("source")
    if isinstance(source, str) and source != _text(raw.get("GrantURL")):
        raw["GrantURL"] = source
    return raw
