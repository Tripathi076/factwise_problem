import json
from datetime import datetime, timezone

from .errors import ValidationError

MAX_NAME = 64
MAX_DESCRIPTION = 128


def utc_now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def parse_request(raw):
    if not isinstance(raw, (str, bytes, bytearray)):
        raise ValidationError("Request must be a JSON string")
    try:
        data = json.loads(raw)
    except ValueError:
        raise ValidationError("Request is not valid JSON") from None
    if not isinstance(data, dict):
        raise ValidationError("Request must be a JSON object")
    return data


def get_text(data, field, max_len, required=True):
    """Return a stripped string field; optional fields default to ''."""
    value = data.get(field)
    if value is None:
        if required:
            raise ValidationError(f"'{field}' is required")
        return ""
    if not isinstance(value, str):
        raise ValidationError(f"'{field}' must be a string")
    value = value.strip()
    if required and not value:
        raise ValidationError(f"'{field}' must not be empty")
    if len(value) > max_len:
        raise ValidationError(f"'{field}' must be at most {max_len} characters")
    return value


def get_id(data, field="id"):
    return get_text(data, field, MAX_NAME)


def get_id_list(data, field, max_items):
    """Return a non-empty list of unique ids, keeping the request order."""
    value = data.get(field)
    if not isinstance(value, list) or not value:
        raise ValidationError(f"'{field}' must be a non-empty list")
    if len(value) > max_items:
        raise ValidationError(f"'{field}' can hold at most {max_items} items")
    ids = []
    for item in value:
        if not isinstance(item, str) or not item.strip():
            raise ValidationError(f"'{field}' must contain only non-empty strings")
        item = item.strip()
        if item not in ids:
            ids.append(item)
    return ids


def get_changes(data, field, allowed):
    """Return the object holding the fields to update, rejecting unknown ones."""
    changes = data.get(field)
    if not isinstance(changes, dict) or not changes:
        raise ValidationError(f"'{field}' must be a non-empty object")
    unknown = sorted(set(changes) - set(allowed))
    if unknown:
        raise ValidationError(f"Unknown field(s) in '{field}': {', '.join(unknown)}")
    return changes


def get_timestamp(data, field):
    """Return the client supplied timestamp normalised to UTC, or now if absent."""
    value = data.get(field)
    if value is None:
        return utc_now()
    if not isinstance(value, str):
        raise ValidationError(f"'{field}' must be an ISO 8601 date-time string")
    text = value.strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        raise ValidationError(f"'{field}' must be an ISO 8601 date-time string") from None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc).isoformat(timespec="seconds")
