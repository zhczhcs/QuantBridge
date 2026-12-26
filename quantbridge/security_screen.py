"""CN screen extracted from security_screen.py. See PORTING.md for boundaries."""
from contextlib import closing
from datetime import date, datetime, time, timedelta
import math
from pathlib import Path
import re
import sqlite3
from threading import BoundedSemaphore

from . import market_calendar as cn_calendar
from .screen_relative_volume import DAILY, INTRADAY, MAX_DAYS, load_relative_volume

OPS = {
    "gt": (">", lambda left, right: left > right),
    "gte": (">=", lambda left, right: left >= right),
    "lt": ("<", lambda left, right: left < right),
    "lte": ("<=", lambda left, right: left <= right),
    "eq": ("=", lambda left, right: left == right),
    "neq": ("!=", lambda left, right: left != right),
}

MAX_ROWS = 10000


SLOT = BoundedSemaphore(1)


CN_CODE = re.compile(r'(?:00[0-3]|30[01]|60[0135]|68[89])\d{3}\Z')


CN_BOARDS = ('沪市主板','深市主板','创业板','科创板')


NUMERIC_OPS = ('gt', 'gte', 'lt', 'lte', 'eq', 'neq')

FIELDS = {
    'board': ('板块 / 交易所', '', 'catalog', 'text'),
    'industry': ('行业（一级至三级）', '', 'industry', 'text'),
    'price': ('最新价 / 收盘价', '', 'quote', 'number'),
    'change_pct': ('涨跌幅', '%', 'quote', 'number'),
    'volume': ('成交量', '股', 'quote', 'number'),
    DAILY: ('日线成交量相对均量', '%', 'daily_volume_baseline', 'relative'),
    INTRADAY: ('近 15 分钟成交量相对均量', '%', 'minute_volume_baseline', 'relative'),
    'above_min5_ma20': ('最新价在 5 分钟 MA20 上方', '', 'min5', 'boolean'),
    'above_vwap': ('最新价在分时均价上方', '', 'vwap', 'boolean'),
}
SOURCE_INFO = {key: (key, 'local', 'SQLite snapshot') for _, _, key, _ in FIELDS.values()}

def reader(path):
    db = sqlite3.connect(Path(path).resolve().as_uri() + '?mode=ro', uri=True, timeout=2)
    db.row_factory = sqlite3.Row
    db.execute('PRAGMA query_only=ON')
    return closing(db)


def bounded(cursor):
    for index, row in enumerate(cursor, 1):
        if index > MAX_ROWS:
            raise ValueError('证券目录超出单次查询上限')
        yield row


def number(value):
    return value if type(value) in (int, float) and math.isfinite(value) else None


def pct(value, ref):
    return 100 * (value / ref - 1) if number(value) is not None and number(ref) is not None and ref > 0 else None


def scaled(value):
    return value / 100_000_000 if number(value) is not None else None


def stamp(raw, zone=cn_calendar.TZ):
    if not raw:
        return None
    if len(raw) == 14 and raw.isascii() and raw.isdigit():
        return (raw[:4] + '-' + raw[4:6] + '-' + raw[6:8] + 'T' +
                raw[8:10] + ':' + raw[10:12] + ':' + raw[12:14] + '+08:00')
    try:
        parsed = datetime.fromisoformat(raw.replace('Z', '+00:00'))
    except (ValueError, AttributeError):
        return None
    return (parsed if parsed.tzinfo else parsed.replace(tzinfo=zone)).isoformat()


def session_target(market, current):
    if market == 'CN':
        local = current.astimezone(cn_calendar.TZ)
        active = cn_calendar.phase(current) in ('trading', 'break') and local.time() < time(15)
        close = cn_calendar.latest_expected_close(current)
    return local.date().isoformat() if active else close, close, active


def view(source, day=None, timestamp=None, name=None):
    label, access, note = SOURCE_INFO[source]
    return {'name': name or label, 'trade_date': day, 'as_of': timestamp, 'access': access, 'note': note}


def cn_board(code):
    if code.startswith(('688', '689')):
        return '科创板'
    if code.startswith(('300', '301')):
        return '创业板'
    return '沪市主板' if code.startswith('6') else '深市主板'


def cn_catalog(db):
    out = {}
    for item in bounded(db.execute('''
        SELECT i.code,s.name AS latest_name,i.name,i.industry_level1,i.industry_level2,i.industry_level3,s.is_st
        FROM stock_industry i LEFT JOIN stocks s USING(code)
        UNION ALL
        SELECT s.code,s.name,s.name,NULL,NULL,NULL,s.is_st FROM stocks s
        WHERE NOT EXISTS(SELECT 1 FROM stock_industry i WHERE i.code=s.code)
    ''')):
        code = item['code']
        if not CN_CODE.fullmatch(code):
            continue
        name = item['latest_name'] or item['name'] or code
        classification = [item[f'industry_level{n}'] for n in (1, 2, 3)]
        out[code] = {'code': code, 'name': name, 'industry': ' / '.join(dict.fromkeys(v for v in classification if v)) or None,
                     'industry_levels': classification, 'board': cn_board(code),
                     'st': bool(item['is_st']) or bool(re.match(r'^\*?ST', name, re.I))}
    return out


def cn_snapshot(target, completed, active, fixed, requested, root, current, timing):
    sources = {key: view(key) for key in SOURCE_INFO}
    with reader(root.parent / 'stock_monitor.db') as stocks:
        rows = cn_catalog(stocks)
        selected, quote_mode = target, 'missing'
        has_close = stocks.execute('SELECT 1 FROM daily_quote_snapshot WHERE date=? AND close>0 LIMIT 1', (target,)).fetchone()
        local = current.astimezone(cn_calendar.TZ)
        same_day = target == local.date().isoformat()
        explicit_live = timing == 'live'
        if not fixed and (explicit_live or (timing == 'auto' and same_day and (active or not has_close))):
            path = root.parent / 'live_quotes.db'
            if path.is_file():
                with reader(path) as db:
                    key = target.replace('-', '')
                    live = db.execute('''SELECT code,name,price,change_pct,turnover,amount,volume_raw volume,vwap,
                        volume_ratio,amplitude,json_extract(payload_json,'$.total_mcap') total_mcap,quote_ts FROM live_quotes
                        WHERE batch_id=(SELECT batch_id FROM snapshot_meta WHERE id=1)
                        AND quote_ts BETWEEN ? AND ? AND price>0''',
                        (key+'093000', min(key+'150100',local.strftime('%Y%m%d%H%M%S'))))
                    if cn_quotes(rows, live, sources, target, '盘中行情快照'):
                        quote_mode = 'live'
                        sources['vwap'] = view('vwap', target, sources['quote']['as_of'])
                        if requested & {"min5", "vwap"}:
                            record_live_metrics(rows, sources, root, target, local)
        if quote_mode != 'live' and not explicit_live:
            day = target if fixed else completed
            selected = day if fixed else stocks.execute(
                'SELECT MAX(date) FROM daily_quote_snapshot WHERE date<=?', (day,)).fetchone()[0] or day
            daily = stocks.execute('''SELECT code,name,close AS price,
                CASE WHEN prev_close>0 THEN 100*(close/prev_close-1) END AS change_pct,
                turnover,amount,volume,volume_ratio,amplitude,total_mcap,quote_ts,NULL vwap
                FROM daily_quote_snapshot WHERE date=? AND close>0''', (selected,))
            if cn_quotes(rows, daily, sources, selected, '共享收盘快照'):
                quote_mode = 'close'
            else:
                final = stocks.execute('''SELECT code,NULL name,close price,change_pct,turnover,amount,NULL volume,
                    NULL volume_ratio,NULL amplitude,NULL total_mcap,source_timestamp quote_ts,NULL vwap
                    FROM daily_klines_final WHERE date=? AND is_final=1 AND close>0''', (selected,))
                if cn_quotes(rows, final, sources, selected, '结算日线'):
                    quote_mode = 'close'
    if quote_mode == 'live' and not active:
        quote_mode = 'snapshot'
    return rows, sources, selected, quote_mode


def cn_quote_volume_multiplier(code):
    return 1 if code.startswith(("688", "689")) else 100


def cn_quotes(rows, cursor, sources, day, name):
    times = []
    seen = 0
    for q in bounded(cursor):
        row = rows.get(q['code'])
        if row is None:
            continue
        seen += 1
        latest = stamp(q['quote_ts'])
        if latest:
            times.append(latest)
        volume = number(q['volume'])
        multiplier = cn_quote_volume_multiplier(q['code'])
        row.update(price=number(q['price']), change_pct=number(q['change_pct']), turnover=number(q['turnover']),
                   amount_yi=scaled(q['amount']), volume=volume*multiplier if volume is not None else None,
                   volume_ratio=number(q['volume_ratio']), amplitude=number(q['amplitude']),
                   market_cap_yi=number(q['total_mcap']), quote_as_of=latest)
        vwap = number(q['vwap'])
        if vwap and vwap > 0:
            row['vwap'] = vwap
    if seen:
        sources['quote'] = view('quote', day, max(times, default=None), name)
    return seen


def prior_cn(day):
    d = date.fromisoformat(day) - timedelta(days=1)
    for _ in range(14):
        if cn_calendar.trading_day(d):
            return d.isoformat()
        d -= timedelta(days=1)
    return None


def record_live_metrics(rows, sources, root, day, current):
    batch_at = datetime.fromisoformat(sources['quote']['as_of'])
    if day == current.date().isoformat() and cn_calendar.phase(current)=='trading':
        reference = current
    else:
        reference = batch_at
    for row in rows.values():
        stamp_value = row.get('quote_as_of')
        if stamp_value and timedelta(0) <= reference - datetime.fromisoformat(stamp_value) <= timedelta(seconds=150) and row.get('vwap'):
            row['above_vwap'] = row['price'] > row['vwap']
    minute_db = root.parent / 'live_minutes.db'
    if not minute_db.is_file():
        return
    selected_day = date.fromisoformat(day)
    clocks = [datetime.combine(selected_day,start,cn_calendar.TZ)+timedelta(minutes=5*i)
              for start in (time(9,30),time(13)) for i in range(1,25)]
    candles = {}
    with reader(minute_db) as db:
        for index, record in enumerate(db.execute('''SELECT b.code,b.ts,b.close,v.captured_at FROM bars b
             JOIN bar_value_seen v USING(code,ts)
             WHERE b.ts>=? AND b.ts<? ORDER BY b.code,b.ts LIMIT 80001''',
             (day,(selected_day+timedelta(days=1)).isoformat())),1):
            if index>80000:
                raise BlockingIOError('盘中分钟缓存超出查询范围')
            row = rows.get(record['code'])
            q_at = row and row.get('quote_as_of')
            if not q_at or not record['close'] or record['close']<=0:
                continue
            end_at = stamp(record['ts'])
            captured = stamp(record['captured_at'])
            if not captured or not end_at:
                continue
            end = datetime.fromisoformat(end_at)
            if not end <= datetime.fromisoformat(captured) <= current:
                continue
            if end <= datetime.fromisoformat(q_at):
                candles.setdefault(record['code'],{})[end] = record['close']
    latest = None
    for code, bars in candles.items():
        row = rows[code]
        q_at = datetime.fromisoformat(row['quote_as_of'])
        if not timedelta(0) <= reference-q_at <= timedelta(seconds=150):
            continue
        last = max(bars)
        if q_at-last > timedelta(minutes=7):
            continue
        window = [clock for clock in clocks if clock<=last][-20:]
        if len(window)!=20 or any(clock not in bars for clock in window):
            continue
        average = round(math.fsum(bars[clock] for clock in window)/20, 10)
        row.update(min5_ma20=average, min5_as_of=last.isoformat(), above_min5_ma20=row['price']>average)
        latest = max(last,latest or last)
    if latest:
        sources['min5'] = view('min5',day,latest.isoformat())


def compact_result(response, conditions, order):
    conditions_view = []
    for c, covered in zip(conditions, response["condition_coverage"]):
        meta = response["coverage"][c["field"]]
        source = meta["source"]
        item = {**c, "unit": meta["unit"], "covered": covered,
                "source": source["name"], "trade_date": source.get("trade_date"), "as_of": source.get("as_of")}
        if covered < response["universe"]:
            item["missing"] = response["universe"] - covered
            item["missing_reason"] = ("本截面无可用值，来源未给出具体原因" if not covered else
                                      "部分证券在该条件缺可用值，来源未给出逐只原因")
            item["source_note"] = source.get("note")
            item["access"] = source.get("access")
        conditions_view.append(item)
    rows = []
    for row in response["items"]:
        checks = []
        for c in conditions:
            f, value = c["field"], c["value"]
            actual = row.get(f)
            check = {"passed": outcome(row, c)}
            if FIELDS[f][3] == "relative":
                comparison = (actual or {}).get(value["days"])
                actual = comparison[0] if comparison is not None else None
                multiplier = (cn_quote_volume_multiplier(row["code"])
                              if f == DAILY and response["market"] == "CN" else 1)
                check["volume_shares"] = comparison[1] * multiplier if comparison is not None else None
                check["mean_volume_shares"] = comparison[2] * multiplier if comparison is not None else None
            elif f == "industry" and c["op"] != "contains" and re.fullmatch(r"[1-3]:.+", value):
                actual = row["industry_levels"][int(value[0]) - 1]
            check["actual"] = actual
            if FIELDS[f][3] == "boolean" and c["op"] in ("gt", "lt"):
                check.update(price=row.get("price"), reference=row.get("vwap" if f=="above_vwap" else "min5_ma20"))
            checks.append(check)
        code = row["code"]
        symbol = ("US." + code.removeprefix("US:") if response["market"] == "US" else
                  ("SH." if code.startswith("6") else "SZ.") + code)
        rows.append({"symbol": symbol, "name": row["name"], "price": row.get("price"),
                     "quote_as_of": row.get("quote_as_of"), "sort_value": row.get(order), "checks": checks})
    n, hits, missing = (response[k] for k in ("universe", "matched", "unknown"))
    if not n:
        state = "empty_universe"
    elif missing == n:
        state = "inputs_missing"
    elif hits and response["sort_unknown"] == hits:
        state = "sort_inputs_missing"
    elif hits and not conditions and response["sort_unknown"]:
        state = "partial_ranking"
    elif hits:
        state = "partial_matches" if missing else "matches"
    else:
        state = "partial_no_match" if missing else "no_match"
    return {**{k:response[k] for k in ("market", "requested_date", "trade_date", "phase", "quote", "theme",
                                      "universe", "matched", "not_matched", "unknown", "sort_unknown", "offset", "next_offset")},
            "status": state, "conditions": conditions_view, "sort": order,
            "sort_unit": response["coverage"].get(order, {}).get("unit"), "rankable": hits - response["sort_unknown"],
            "items": rows}


def criteria(payload):
    market = payload.get('market','CN')
    if market != 'CN':
        raise ValueError('仅支持 CN')
    available = tuple(FIELDS)
    mode = payload.get('mode','all')
    if mode not in ('all','any'):
        raise ValueError('请选择全部满足或任一满足')
    conditions = payload.get('conditions',[])
    if not isinstance(conditions,list) or len(conditions)>12:
        raise ValueError('最多可组合 12 个条件')
    for index, condition in enumerate(conditions, 1):
        if not isinstance(condition,dict) or set(condition) != {'field','op','value'}:
            raise ValueError('筛选条件格式有误')
        field, op, value = condition['field'],condition['op'],condition['value']
        if field not in available:
            raise ValueError(f'{market} 不支持字段 {field!r}；用 python -m quantbridge tool 查看合法字段')
        if FIELDS[field][3]=='text':
            if op not in ('contains','eq','neq') or not isinstance(value,str) or not 1<=len(value.strip())<=50:
                raise ValueError('文字条件请输入 1 至 50 个字符')
            condition['value'] = value.strip()
        elif FIELDS[field][3]=='boolean':
            if op not in ('eq','gt','lt') or type(value) is not bool or (op!='eq' and value is not True):
                raise ValueError(f'条件 {index}（{field}）：使用 eq true/false 或 gt true、lt true')
        elif FIELDS[field][3]=='event':
            if op!='eq' or value not in ('up','down'):
                raise ValueError(f'条件 {index}（{field}）：使用 eq up（金叉）或 eq down（死叉）')
        elif FIELDS[field][3]=='relative':
            if (op not in NUMERIC_OPS or not isinstance(value,dict) or set(value)!={'days','percent'}
                or type(value['days']) is not int or not 1<=value['days']<=MAX_DAYS
                or number(value['percent']) is None or not 0<=value['percent']<=10000):
                raise ValueError(f'条件 {index}（{field}）：相对量需要 days（1–30）和 percent（0–10000），例如 5:130')
        elif op not in NUMERIC_OPS or number(value) is None or abs(value)>1e12:
            raise ValueError(f'条件 {index}（{field}）：用有限数值，操作符可选 gt、gte、lt、lte、eq、neq')
    order = payload.get('sort','change_pct')
    direction = payload.get('direction','desc')
    if order not in (*available,'code') or order in (DAILY,INTRADAY) or direction not in ('asc','desc'):
        raise ValueError('排序字段无效')
    offset = payload.get('offset',0)
    if type(offset) is not int or not 0<=offset<MAX_ROWS:
        raise ValueError('分页超出范围')
    limit = payload.get('limit',100)
    if type(limit) is not int or not 1<=limit<=100:
        raise ValueError('每页请选择 1 至 100 只')
    return market, available, mode, conditions, order, direction, offset, limit


def outcome(row, condition):
    field = condition['field']
    actual = row.get(field)
    if actual is None:
        return None
    op, value = condition['op'], condition['value']
    if FIELDS[field][3]=='relative':
        compared = actual.get(value['days'])
        return OPS[op][1](compared[0],value['percent']) if compared is not None else None
    if field == 'industry' and op != 'contains' and re.fullmatch(r'[1-3]:.+', value):
        level, value = value.split(':', 1)
        actual = row['industry_levels'][int(level)-1]
        if actual is None:
            return None
    if FIELDS[field][3]=='boolean' and op!='eq':
        reference = row['vwap' if field=='above_vwap' else 'min5_ma20']
        return OPS[op][1](row['price'],reference)
    return value.casefold() in actual.casefold() if op == 'contains' else OPS[op][1](actual,value)


def screen(payload, current, root, *, trace=None):
    if not isinstance(payload,dict):
        raise ValueError('请输入筛选参数')
    result_view = payload.get("result_view", "full")
    if result_view not in ("compact", "full"):
        raise ValueError("result_view 可选 compact 或 full")
    compact = result_view == "compact"
    if compact:
        allowed = {"market","timing","date","mode","boards","include_st","theme","sort","direction","offset",
                   "limit","conditions","result_view"}
        unexpected = set(payload) - allowed
        if unexpected:
            raise ValueError("精简筛选不支持参数：" + ", ".join(sorted(unexpected)))
    market, available, mode, conditions, order, direction, offset, limit = criteria(payload)
    target, completed, active = session_target(market, current)
    if not target or not completed:
        raise ValueError('该市场交易日历尚未就绪')
    timing = payload.get('timing','auto')
    if timing not in ('auto','close','live') or (timing=='live' and market!='CN'):
        raise ValueError('这个市场没有开放所选时点')
    if payload.get('theme') or payload.get('choices'):
        raise ValueError('Theme membership and catalog choices are not exported')
    theme = board = None
    boards = payload.get('boards', [])
    if not isinstance(boards, list) or any(b not in CN_BOARDS for b in boards):
        raise ValueError('Unsupported board')
    if timing=='close':
        target,active = completed,False
    fixed = payload.get('date')
    if fixed:
        if timing=='live':
            raise ValueError('指定日期请使用收盘查询')
        if not isinstance(fixed,str) or date.fromisoformat(fixed).isoformat()!=fixed or fixed>completed:
            raise ValueError('请选择已结束的交易日，查今天盘中请用自动日期')
        trading = cn_calendar.trading_day
        if trading(date.fromisoformat(fixed)) is not True:
            raise ValueError('所选日期没有已确认的交易时段')
    if not SLOT.acquire(blocking=False):
        raise BlockingIOError('筛选繁忙，请稍后重试')
    try:
        fields = ({c["field"] for c in conditions} | {"price", order}) - {"code"} if compact else set(available)
        requested = {FIELDS[field][2] for field in fields}
        if market=='CN':
            rows,sources,day,phase = cn_snapshot(fixed or target,completed,active,bool(fixed),requested,root,current,timing)
            for field in (DAILY,INTRADAY):
                source = FIELDS[field][2]
                sources[source] = view(source)
            relative_conditions = [c for c in conditions if c['field'] in (DAILY,INTRADAY)]
            if relative_conditions:
                scope = {c:r for c,r in rows.items()
                         if (payload.get('include_st') is True or not r['st'])
                         and (not boards or r['board'] in boards)}
                macd_end = None
                dates = load_relative_volume(scope,root,day,completed if phase=='live' else day,
                                             current.astimezone(cn_calendar.TZ),phase,relative_conditions,macd_end)
                for field,last in dates.items():
                    if last:
                        key = FIELDS[field][2]
                        sources[key] = view(key,last[:10],stamp(last) if field==INTRADAY else None)
    finally:
        SLOT.release()
    scoped = [r for r in rows.values() if market!='CN' or payload.get('include_st') is True or not r['st']]
    if boards:
        scoped = [r for r in scoped if r['board'] in boards]
    matches, unknown = [], 0
    usable = [0]*len(conditions)
    for row in scoped:
        if trace is not None:
            trace[row["code"]] = (row, "miss")
        values = [outcome(row,c) for c in conditions]
        for i, value in enumerate(values):
            usable[i] += value is not None
        if not values:
            if theme or compact:
                matches.append(row)
            continue
        if (mode=='all' and all(v is True for v in values)) or (mode=='any' and True in values):
            matches.append(row)
        elif None in values and (mode=='any' or False not in values):
            unknown += 1
            if trace is not None:
                trace[row["code"]] = (row, "unknown")
    if trace is not None:
        for row in matches:
            trace[row["code"]] = (row, "match")
    matches.sort(key=lambda r:r['code'])
    known = [r for r in matches if r.get(order) is not None]
    known.sort(key=lambda r:r[order], reverse=direction=='desc')
    results = known+[r for r in matches if r.get(order) is None]
    coverage = {
        f:{'name':FIELDS[f][0], 'unit':FIELDS[f][1], 'type':FIELDS[f][3],
           'source':sources[FIELDS[f][2]], 'covered':sum(r.get(f) is not None for r in scoped)}
        for f in available if f in fields
    }
    response = {
        'market':market,'requested_date':fixed or target,'trade_date':day,'phase':phase,'universe':len(scoped),
        'coverage':coverage,'quote':sources['quote'],'matched':len(matches),'unknown':unknown,
        'not_matched':len(scoped)-len(matches)-unknown if conditions or theme or compact else None,
        'condition_coverage':usable,
        'theme':None,
        'sort_unknown':len(matches)-len(known),
        'offset':offset,'items':results[offset:offset+limit],'next_offset':offset+limit if len(results)>offset+limit else None,
    }
    response['coverage']['price']['unit'] = '元'
    if compact:
        return {**compact_result(response, conditions, order), "mode": mode, "direction": direction}
    return response
