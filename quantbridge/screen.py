"""Adapters for the original CN screen. HTTP only reads fixtures."""

from .fixtures import fixture
from .security_screen import screen as run, FIELDS, INTRADAY

PROPERTIES = {
    "slot": {"type": "integer", "minimum": 1, "maximum": 24},
    "conditions": {
        "type": "array",
        "maxItems": 12,
        "items": {
            "type": "object",
            "required": ["field", "op", "value"],
            "properties": {
                "field": {"enum": list(FIELDS)},
                "op": {"enum": ["gt", "gte", "lt", "lte", "eq", "neq", "contains"]},
                "value": {},
            },
            "additionalProperties": False,
        },
    },
    "mode": {"enum": ["all", "any"]},
    "sort": {"type": "string"},
    "direction": {"enum": ["asc", "desc"]},
    "offset": {"type": "integer"},
    "limit": {"type": "integer"},
    "boards": {"type": "array", "items": {"type": "string"}},
    "include_st": {"type": "boolean"},
    "timing": {"enum": ["auto", "live", "close"]},
    "date": {"type": "string"},
    "market": {"enum": ["CN"]},
}
TOOL = {
    "name": "screen_stocks",
    "description": "Screen synthetic CN snapshots. Relative volume uses {days, percent}.",
    "parameters": {
        "type": "object",
        "properties": PROPERTIES,
        "additionalProperties": False,
    },
}


def preset(change=1):
    return [
        {"field": "change_pct", "op": "gte", "value": change},
        {"field": INTRADAY, "op": "gte", "value": {"days": 5, "percent": 130}},
    ]


def screen(params, *, folder=None, now=None):
    if not isinstance(params, dict) or set(params) - PROPERTIES.keys():
        raise ValueError("Expected supported screen arguments")
    payload = {"conditions": preset(), "result_view": "compact", **params}
    if folder is not None or now is not None:
        if (
            folder is None
            or now is None
            or now.tzinfo is None
            or "slot" in params
            or not folder.is_dir()
        ):
            raise ValueError(
                "Provide an existing data directory and zoned --as-of without slot"
            )
        return run(payload, now, folder.resolve() / "engine")
    slot = payload.pop("slot", 24)
    if type(slot) is not int or not 1 <= slot <= 24:
        raise ValueError("slot must be 1..24")
    with fixture(slot) as (root, current):
        return run(payload, current, root)
