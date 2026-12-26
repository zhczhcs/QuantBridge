"""Relative-volume baselines, read only for explicitly requested screen conditions."""
from contextlib import closing
from datetime import date, datetime, timedelta
import math
from pathlib import Path
import sqlite3

from .cn_minute_macd import slots
from .market_calendar import trading_day


DAILY = 'daily_relative_volume'
INTRADAY = 'intraday_relative_volume'
MAX_DAYS = 30


def prior_sessions(day, count, is_trading=trading_day):
    today = date.fromisoformat(day)
    days = []
    for offset in range(1, count*3+15):
        previous = today-timedelta(days=offset)
        if is_trading(previous) is True:
            days.append(previous.isoformat())
            if len(days)==count:
                break
    return days


def connect(path):
    return closing(sqlite3.connect(Path(path).resolve().as_uri()+'?mode=ro',uri=True,timeout=2))


def valid(value):
    return isinstance(value,(int,float)) and value>=0 and math.isfinite(value)


def baselines(samples, days, periods):
    if len(samples)!=len(days):
        return {}
    out = {}
    for n in periods:
        if len(days)<n:
            continue
        window = samples[:n]
        if all(valid(value) for value in window):
            mean = math.fsum(window)/n
            if mean>0:
                out[n] = mean
    return out


def daily_relative(rows, root, day, periods):
    days = prior_sessions(day,max(periods))
    observations = {}
    scope = set(rows)
    with connect(root.parent/'stock_monitor.db') as db:
        for chosen in [day,*days]:
            observations[chosen] = {code:v for code,v in db.execute(
                'SELECT code,volume FROM daily_quote_snapshot WHERE date=? LIMIT 10000',(chosen,))
                if code in scope and valid(v)}
    return {
        code: {n:(100*current/base,current,base) for n,base in baselines(
            [observations[d].get(code) for d in days],days,periods).items()}
        for code,current in observations[day].items()
    }


def minute_window(day, end):
    return [ts for ts in slots(date.fromisoformat(day)) if ts<=end][-3:]


def live_minutes(db, times, codes, read_until):
    if len(times)!=3:
        return {}
    slots_sql = ','.join('?' for _ in times)
    sql = f'''SELECT code,b.vol FROM bars b JOIN bar_value_seen v USING(code,ts)
                WHERE b.ts IN ({slots_sql}) AND v.captured_at<=? LIMIT 30001'''
    values = {}
    for index,(code,volume) in enumerate(db.execute(sql,(*times,read_until)),1):
        if index>30000:
            raise BlockingIOError('分钟成交量超出查询范围')
        if code in codes and valid(volume):
            values.setdefault(code,[]).append(volume)
    return {code:math.fsum(quantities) for code,quantities in values.items() if len(quantities)==3}


def intraday_relative(rows, root, day, now, phase, periods, macd_end=None):
    previous = prior_sessions(day,max(periods))
    history = root.parent/'min5.db'
    live = root.parent/'live_minutes.db'
    if phase not in ('live','snapshot') or not live.is_file() or not history.is_file():
        return {},None
    as_of = now.replace(tzinfo=None).isoformat(sep=' ',timespec='seconds')
    eligible = [t for t in slots(date.fromisoformat(day)) if t<=as_of][-2:]
    if not eligible:
        return {},None
    with connect(live) as db:
        end = macd_end or db.execute('''SELECT MAX(b.ts) FROM bars b JOIN bar_value_seen v USING(code,ts)
            WHERE b.ts BETWEEN ? AND ? AND v.captured_at<=?''',(eligible[0],eligible[-1],now.isoformat())).fetchone()[0]
        if not end:
            return {},None
        window = minute_window(day,end)
        current = live_minutes(db,window,set(rows),now.isoformat())
    if not current or not previous:
        return {},end
    clocks = [t[10:] for t in window]
    times = [d+c for d in previous for c in clocks]
    sql = 'SELECT ts,volume FROM min5_bars WHERE code=? AND ts IN ('+','.join('?' for _ in times)+')'
    comparisons = {}
    with connect(history) as db:
        for code,value in current.items():
            found = {ts:v for ts,v in db.execute(sql,(code,*times)) if valid(v)}
            samples = []
            for d in previous:
                window_total = [found.get(d+c) for c in clocks]
                samples.append(math.fsum(window_total) if None not in window_total else None)
            comparisons[code] = {n:(100*value/base,value,base) for n,base in baselines(samples,previous,periods).items()}
    return comparisons,end


def load_relative_volume(rows, root, day, day_for_daily, now, phase, conditions, macd_end):
    dates = {}
    for field in (DAILY,INTRADAY):
        periods = {c['value']['days'] for c in conditions if c['field']==field}
        if not periods:
            continue
        if field==DAILY:
            values = daily_relative(rows,root,day_for_daily,periods)
            at = day_for_daily
        else:
            values,at = intraday_relative(rows,root,day,now,phase,periods,macd_end)
        dates[field] = at
        for code, windows in values.items():
            if windows:
                rows[code][field] = windows
    return dates
