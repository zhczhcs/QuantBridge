"""CN session calendar for 2026 only."""
import datetime as dt

TZ = dt.timezone(dt.timedelta(hours=8))


HOLIDAYS = (("2026-01-01", "2026-01-03"), ("2026-02-15", "2026-02-23"),
            ("2026-04-04", "2026-04-06"), ("2026-05-01", "2026-05-05"),
            ("2026-06-19", "2026-06-21"), ("2026-09-25", "2026-09-27"),
            ("2026-10-01", "2026-10-07"))


def trading_day(day):
    if day.year != 2026:
        return None
    return day.weekday() < 5 and not any(a <= day.isoformat() <= b for a, b in HOLIDAYS)


def phase(current):
    current = current.astimezone(TZ)
    opened = trading_day(current.date())
    clock = current.strftime('%H:%M:%S')
    if opened is None:
        return 'unknown'
    if not opened:
        return 'closed'
    if '09:30:00' <= clock <= '11:30:00' or '13:00:00' <= clock <= '15:00:00':
        return 'trading'
    return 'break' if '11:30:00' < clock < '13:00:00' else 'outside'


def latest_expected_close(current):
    current = current.astimezone(TZ)
    day = current.date()
    if current.strftime('%H:%M') < '15:00':
        day -= dt.timedelta(days=1)
    for _ in range(30):
        opened = trading_day(day)
        if opened is None:
            return None
        if opened:
            return day.isoformat()
        day -= dt.timedelta(days=1)
    return None
