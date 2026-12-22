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
from decimal import Decimal, InvalidOperation
from typing import Any
from uuid import NAMESPACE_URL, uuid5

from pydantic import HttpUrl, TypeAdapter

_TAG_RE = re.compile(r"<[^>]*>")
_STATUS_TO_COMMON = {"active": "open", "closed": "closed", "forecasted": "forecasted"}
_STATUS_FROM_COMMON = {"open": "active", "closed": "closed", "forecasted": "forecasted"}

# California's applicant labels are coarser than the CommonGrants enum, so only
# confident matches use a standard value; everything else is ``custom`` with the
# original label preserved.
_APPLICANT_TO_COMMON = {"individual": "individual", "tribal government": "government_tribal"}
_APPLICANT_FROM_COMMON = {"individual": "Individual", "government_tribal": "Tribal Government"}

_NUMBER = r"(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?"
_UNIT = r"billion|million|thousand|bn|b|m|k"
_CASH = rf"\$\s*{_NUMBER}(?:\s*(?:{_UNIT}))?"
_SINGLE_CASH = re.compile(rf"^\s*\$?\s*({_NUMBER})(?:\s*({_UNIT}))?\s*$", re.IGNORECASE)
_RANGE_CASH = re.compile(
    rf"^(?:between\s+)?({_CASH})\s*(?:and\s+|to\s+|[-–—]\s*)({_CASH})$", re.IGNORECASE
)
_BOUND_CASH = re.compile(
    r"^(?:(up to|maximum|max|at most|no more than|at least|minimum|min|starting at|no less than)\s+)?"
    rf"({_CASH})$",
    re.IGNORECASE,
)
_LOWER_BOUNDS = {"minimum", "min", "at least", "starting at", "no less than"}
_POWERS = {"b": 9, "bn": 9, "billion": 9, "m": 6, "million": 6, "k": 3, "thousand": 3}
_DATETIME_RE = re.compile(r"^(\d{4}-\d{2}-\d{2})(?:[ T](\d{2}:\d{2}:\d{2})(?:\.\d+)?)?")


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


def parse_financial(raw: Any) -> dict[str, str] | None:
    """Parse one unambiguous CA dollar amount (``"$2 million"``) into Money, else None."""
    match = _SINGLE_CASH.match(raw) if isinstance(raw, str) else None
    if not match:
        return None
    try:
        amount = Decimal(match.group(1).replace(",", ""))
    except InvalidOperation:
        return None
    amount *= Decimal(10) ** _POWERS.get((match.group(2) or "").lower(), 0)
    if amount != amount.quantize(Decimal("0.01")):
        return None
    return {"amount": f"{amount:.2f}", "currency": "USD"}


def parse_amount_range(raw: Any) -> tuple[dict[str, str] | None, dict[str, str] | None]:
    """Parse only complete, unambiguous award ranges; raw text stays in caSourceRecord."""
    text = _text(raw)
    if not text:
        return None, None
    ranged = _RANGE_CASH.match(text)
    if ranged:
        low, high = parse_financial(ranged.group(1)), parse_financial(ranged.group(2))
        if low and high and Decimal(low["amount"]) <= Decimal(high["amount"]):
            return low, high
        return None, None
    bound = _BOUND_CASH.match(text)
    if not bound:
        return None, None
    amount = parse_financial(bound.group(2))
    if (bound.group(1) or "").lower() in _LOWER_BOUNDS:
        return amount, None
    return None, amount


_NEEDS_SOURCE = "customFields.caSourceRecord is required for lossless reverse conversion"
_URL = TypeAdapter(HttpUrl)


def _normalized_url(value: str) -> str:
    """The form CommonGrants serializes ``source`` in (e.g. bare hosts gain a ``/``)."""
    try:
        return str(_URL.validate_python(value))
    except ValueError:
        return value


def _event_key(event: Any) -> Any:
    """The mapped parts of an event; ignores defaults the SDK adds on serialization."""
    if not isinstance(event, Mapping):
        return None
    return tuple(event.get(k) for k in ("name", "eventType", "date", "time", "details"))


def _split_datetime(value: Any) -> tuple[str, str | None] | None:
    match = _DATETIME_RE.match(_text(value))
    return (match.group(1), match.group(2)) if match else None


def _single_date_event(name: str, value: Any) -> dict[str, Any] | None:
    parts = _split_datetime(value)
    if parts is None:
        return None
    return {"name": name, "eventType": "singleDate", "date": parts[0], "time": parts[1]}


def _funding(raw: Mapping[str, Any]) -> dict[str, Any] | None:
    low, high = parse_amount_range(raw.get("EstAmounts"))
    total = parse_financial(_text(raw.get("EstAvailFunds")))
    if not (low or high or total):
        return None
    return {
        "details": None,
        "totalAmountAvailable": total,
        "minAwardAmount": low,
        "maxAwardAmount": high,
        "minAwardCount": None,
        "maxAwardCount": None,
        "estimatedAwardCount": None,
    }


def _key_dates(raw: Mapping[str, Any]) -> dict[str, Any] | None:
    post = _single_date_event("Open Date", raw.get("OpenDate"))
    close = _single_date_event("Application Deadline", raw.get("ApplicationDeadline"))
    others: dict[str, Any] = {}
    for column, key, name in (
        ("ExpAwardDate", "expectedAwardDate", "Expected Award Date"),
        ("AwardPeriod", "awardPeriod", "Award Period"),
    ):
        details = _text(raw.get(column))
        if details:
            others[key] = {"name": name, "eventType": "other", "details": details}
    if not (post or close or others):
        return None
    return {"postDate": post, "closeDate": close, "otherDates": others or None}


def _applicant_types(raw: Mapping[str, Any]) -> list[dict[str, Any]] | None:
    labels = [part.strip() for part in _text(raw.get("ApplicantType")).split(";") if part.strip()]
    types = []
    for label in labels:
        mapped = _APPLICANT_TO_COMMON.get(label.lower())
        types.append(
            {"value": mapped, "customValue": None, "description": None}
            if mapped
            else {"value": "custom", "customValue": label, "description": None}
        )
    return types or None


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

    common = _omit_nulls(
        {
            "id": portal_id_to_uuid(raw["PortalID"]),
            "title": _text(raw.get("Title")),
            "description": description,
            "status": _status_to_common(raw.get("Status")),
            "source": source,
            "funding": _funding(raw),
            "keyDates": _key_dates(raw),
            "acceptedApplicantTypes": _applicant_types(raw),
            "customFields": custom_fields,
            "createdAt": last_modified,
            "lastModifiedAt": last_modified,
        }
    )
    # The source record keeps its own nulls so the reverse mapping stays lossless.
    common["customFields"]["caSourceRecord"]["value"] = raw
    return common


def _omit_nulls(value: Any) -> Any:
    """Core optional properties may be omitted, but never sent as null."""
    if isinstance(value, dict):
        return {k: _omit_nulls(v) for k, v in value.items() if v is not None}
    if isinstance(value, list):
        return [_omit_nulls(item) for item in value]
    return value


def from_common_dict(opportunity: Mapping[str, Any]) -> dict[str, Any]:
    """Recover a CA record, rejecting inputs without lossless provenance."""
    custom_fields = opportunity.get("customFields")
    if not isinstance(custom_fields, Mapping):
        raise ValueError(_NEEDS_SOURCE)  # noqa: TRY004
    source_field = custom_fields.get("caSourceRecord")
    if not isinstance(source_field, Mapping) or not isinstance(source_field.get("value"), Mapping):
        raise ValueError(_NEEDS_SOURCE)  # noqa: TRY004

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
    if isinstance(source, str) and source != _normalized_url(_text(raw.get("GrantURL"))):
        raw["GrantURL"] = source
    modified = _text(opportunity.get("lastModifiedAt"))
    if modified and modified != _iso_timestamp(raw.get("LastUpdated")):
        raw["LastUpdated"] = modified.removesuffix("Z")
    agency = _text(((custom_fields.get("agency") or {}).get("value") or {}).get("name"))
    if agency != _text(raw.get("AgencyDept")):
        raw["AgencyDept"] = agency
    categories = list((custom_fields.get("caCategories") or {}).get("value") or [])
    if categories != [c.strip() for c in _text(raw.get("Categories")).split(";") if c.strip()]:
        raw["Categories"] = "; ".join(categories)
    _write_back_funding(raw, opportunity.get("funding"))
    _write_back_dates(raw, opportunity.get("keyDates"))
    _write_back_applicant_types(raw, opportunity.get("acceptedApplicantTypes"))
    return raw


def _unrepresentable(field: str) -> ValueError:
    return ValueError(f"{field} has no lossless California representation")


def _cash(money: Any, field: str) -> str | None:
    if not money:
        return None
    amount = money.get("amount") if isinstance(money, Mapping) else None
    if money.get("currency") != "USD" or not isinstance(amount, str):
        raise _unrepresentable(field)
    if parse_financial(amount) is None:
        raise _unrepresentable(field)
    return f"${amount}"


def _write_back_funding(raw: dict[str, Any], funding: Any) -> None:
    """Write funding back only if a consumer changed it from the source projection."""
    funding = funding if isinstance(funding, Mapping) else {}
    baseline = _funding(raw) or {}
    keys = ("totalAmountAvailable", "minAwardAmount", "maxAwardAmount")
    wanted = {key: funding.get(key) for key in keys}
    before = {key: baseline.get(key) for key in keys}
    if wanted["totalAmountAvailable"] != before["totalAmountAvailable"]:
        total = _cash(wanted["totalAmountAvailable"], "funding.totalAmountAvailable")
        raw["EstAvailFunds"] = total or ""
    if (wanted["minAwardAmount"], wanted["maxAwardAmount"]) != (
        before["minAwardAmount"],
        before["maxAwardAmount"],
    ):
        low = _cash(wanted["minAwardAmount"], "funding.minAwardAmount")
        high = _cash(wanted["maxAwardAmount"], "funding.maxAwardAmount")
        raw["EstAmounts"] = (
            f"{low} to {high}" if low and high else f"At least {low}" if low else high or ""
        )


def _event_datetime(event: Any, field: str) -> str:
    if not event:
        return ""
    if not isinstance(event, Mapping) or event.get("eventType") != "singleDate":
        raise _unrepresentable(field)
    date, time = str(event.get("date")), event.get("time")
    return f"{date} {time}" if time else date


def _write_back_dates(raw: dict[str, Any], key_dates: Any) -> None:
    key_dates = key_dates if isinstance(key_dates, Mapping) else {}
    baseline = _key_dates(raw) or {}
    for column, field in (("OpenDate", "postDate"), ("ApplicationDeadline", "closeDate")):
        if _event_key(key_dates.get(field)) != _event_key(baseline.get(field)):
            raw[column] = _event_datetime(key_dates.get(field), f"keyDates.{field}")
    wanted = key_dates.get("otherDates") or {}
    before = baseline.get("otherDates") or {}
    for column, key in (("ExpAwardDate", "expectedAwardDate"), ("AwardPeriod", "awardPeriod")):
        if _event_key(wanted.get(key)) != _event_key(before.get(key)):
            event = wanted.get(key)
            if event and (event.get("eventType") != "other" or not event.get("details")):
                raise _unrepresentable(f"keyDates.otherDates.{key}")
            raw[column] = event["details"] if event else ""


def _write_back_applicant_types(raw: dict[str, Any], types: Any) -> None:
    if (types or None) == _applicant_types(raw):
        return
    labels = []
    for item in types or []:
        value = item.get("value")
        label = item.get("customValue") if value == "custom" else _APPLICANT_FROM_COMMON.get(value)
        if not label:
            raise _unrepresentable("acceptedApplicantTypes")
        labels.append(label)
    raw["ApplicantType"] = "; ".join(labels)
