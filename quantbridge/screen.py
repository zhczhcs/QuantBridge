"""Single source of truth for the CLI, HTTP tool and browser replay."""

from collections import Counter
from math import isfinite
from .feed import LOOKBACK, SLOTS, SYMBOLS, clock, sample

KEYS = ("slot", "min_change_pct", "min_rvol", "detail")
SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "slot": {"type": "integer", "minimum": 1, "maximum": SLOTS, "default": SLOTS},
        "min_change_pct": {
            "type": "number",
            "minimum": -100,
            "maximum": 100,
            "default": 1,
        },
        "min_rvol": {"type": "number", "minimum": 0, "maximum": 100, "default": 1.3},
        "detail": {"type": "boolean", "default": False},
    },
}
TOOL = {
    "name": "screen_stocks",
    "description": "Screen synthetic stocks by percent change and same-time relative volume. "
    "Unknown means incomplete evidence. Slots 1 to 24 end at 09:35 to 11:30.",
    "parameters": SCHEMA,
}


def validate(params):
    if not isinstance(params, dict) or set(params) - set(KEYS):
        raise ValueError("Expected an object containing only " + ", ".join(KEYS))
    for key, value in params.items():
        spec = SCHEMA["properties"][key]
        types = {"boolean": (bool,), "integer": (int,), "number": (int, float)}
        if type(value) not in types[spec["type"]]:
            raise ValueError("Invalid type for " + key)
        if key != "detail" and not (
            spec["minimum"] <= value <= spec["maximum"] and isfinite(value)
        ):
            raise ValueError("Out of range: " + key)


def measure(symbol, bars, slot):
    today = [bars.get((0, n)) for n in range(1, slot + 1)]
    prev = bars.get((-1, SLOTS))
    issues = []
    change = None
    if today[-1] is None:
        issues.append("missing_current_bar")
    if not prev or prev.close <= 0:
        issues.append("missing_previous_close")
    elif today[-1]:
        change = round(100 * (today[-1].close / prev.close - 1), 2)

    volume = None
    if all(today):
        volume = sum(b.shares for b in today)
    elif today[-1]:
        issues.append("gap_in_session")

    totals = []
    for day in range(-LOOKBACK, 0):
        window = [bars.get((day, n)) for n in range(1, slot + 1)]
        totals.append(sum(b.shares for b in window) if all(window) else None)
    mean = None
    if None in totals:
        issues.append("incomplete_history")
    else:
        mean = sum(totals) / LOOKBACK
        if not mean:
            issues.append("zero_baseline")
    ratio = round(volume / mean, 2) if mean and volume is not None else None
    return dict(
        symbol=symbol,
        change_pct=change,
        rvol=ratio,
        issues=issues,
        evidence=dict(
            previous_close=prev.close if prev else None,
            close=today[-1].close if today[-1] else None,
            shares=volume,
            prior_shares=totals,
            mean_shares=mean,
            missing_slots=[i for i, bar in enumerate(today, 1) if not bar],
            bars=[
                dict(close=b.close, raw=b.volume, unit=b.unit, shares=b.shares)
                if b
                else None
                for b in today
            ],
        ),
    )


def screen(params, feed=None):
    validate(params)
    args = {k: params.get(k, SCHEMA["properties"][k]["default"]) for k in KEYS}
    books = {s: {} for s in SYMBOLS}
    for b in sample() if feed is None else feed:
        if b.day > 0 or (b.day == 0 and b.slot > args["slot"]):
            continue
        book = books[b.symbol]
        if (b.day, b.slot) in book:
            raise ValueError("Duplicate bar")
        book[b.day, b.slot] = b

    rows = []
    for symbol, book in books.items():
        row = measure(symbol, book, args["slot"])
        if row["issues"]:
            status = "unknown"
        elif (
            row["change_pct"] >= args["min_change_pct"]
            and row["rvol"] >= args["min_rvol"]
        ):
            status = "match"
        else:
            status = "miss"
        row["status"] = status
        if not args["detail"]:
            del row["evidence"]
        rows.append(row)
    counts = Counter(r["status"] for r in rows)
    return dict(
        dataset="synthetic",
        as_of=clock(args["slot"]),
        filters=args,
        counts={k: counts[k] for k in ("match", "miss", "unknown")},
        rows=rows,
    )
