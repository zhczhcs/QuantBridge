"""Public market sections only. No account or local journal adapters."""

def pick(row, *keys):
    return {key: row[key] for key in keys if row.get(key) is not None}


def published_section(section):
    meta = pick(section, "status", "source", "trade_date", "data_as_of")
    coverage = section.get("coverage") or {}
    if coverage.get("reason"):
        meta["reason"] = coverage["reason"]
    return meta or {"status": "missing"}


def summarize_market(board):
    result = pick(board, "trade_date", "phase", "data_phase", "data_as_of", "source")
    result["indices"] = [pick(row, "symbol", "name", "date", "data_as_of", "change_pct", "daily")
                         for row in board.get("indices", [])]
    breadth = board.get("breadth")
    if isinstance(breadth, dict):
        result["breadth"] = pick(breadth, "up", "down", "flat", "valid")
    return result


def summarize_snapshot(snapshot):
    sections = snapshot.get("sections", {})
    result = {}
    for name in ("quote", "daily_bars", "minute_bars", "sector"):
        section = sections.get(name, {})
        data = section.get("data") or {}
        summary = published_section(section)
        if name == "quote":
            summary.update(pick(data, "price", "previous_close", "change_pct"))
            summary["units"] = section.get("units", {}).get("price")
        elif name in ("daily_bars", "minute_bars"):
            bar = next((b for b in reversed(data.get("items", [])) if b.get("is_final") is True), {})
            summary["last_final_bar"] = pick(bar, "trade_date", "end", "open", "high", "low", "close", "basis", "source", "volume", "volume_unit") or None
            if bar and bar.get("trade_date") != section.get("trade_date"):
                summary["note"] = "最后完整K线日期与该组日期不同"
        elif name == "sector":
            summary.update(pick(data, "type", "id"))
            summary.update(pick(data.get("board") or {}, "name", "average_pct", "count", "up_count", "daily_pct"))
        result[name] = summary
    news = sections.get("instrument_news", {})
    result["instrument_news"] = published_section(news)
    headlines = (news.get("data") or {}).get("items", [])
    result["instrument_news"]["latest_in_archive"] = [pick(r, "published", "title", "source_name", "url")
                                                       for r in headlines[:2]]
    tech = sections.get("technical_indicators", {})
    result["technical_indicators"] = published_section(tech)
    sma = {r["field"]: r["value"] for r in (tech.get("data") or {}).get("items", [])
           if r.get("type") == "SMA" and r.get("field") in ("ma5","ma20","ma60") and r.get("value") is not None}
    if sma:
        result["technical_indicators"].update(sma)
    return result


import json


def screen_value(field, value):
    if field in ("daily_relative_volume", "intraday_relative_volume") and ":" in value and not value.startswith("{"):
        days, percent = value.split(":", 1)
        return {"days": int(days), "percent": float(percent)}
    if field in ("board", "industry"):
        return value
    try:
        return json.loads(value)
    except json.JSONDecodeError:
        return value
