"""Local SQL fixtures only. The engine reads the original table shapes in read-only mode."""

from contextlib import contextmanager, closing
from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory
import sqlite3

from .feed import sample, clock, SYMBOLS
from .market_calendar import TZ
from .screen_relative_volume import prior_sessions
from .security_screen import cn_quote_volume_multiplier

DAY = "2026-06-12"
CODES = {
    name: f"{'688' if i % 2 else '600'}{900 + i:03d}" for i, name in enumerate(SYMBOLS)
}


def instant(slot):
    return datetime.fromisoformat(DAY + "T" + clock(slot)).replace(tzinfo=TZ)


@contextmanager
def database(folder, filename):
    with closing(sqlite3.connect(folder / filename)) as db, db:
        yield db


@contextmanager
def fixture(slot):
    # Only the input snapshot changes with the replay clock. No trading logic here.
    with TemporaryDirectory() as tmp:
        folder = Path(tmp)
        root = folder / "engine"
        root.mkdir()
        dates = [DAY] + prior_sessions(DAY, 6)
        bars = {(b.symbol, b.day, b.slot): b for b in sample()}
        with (
            database(folder, "stock_monitor.db") as stocks,
            database(folder, "live_quotes.db") as quotes,
            database(folder, "live_minutes.db") as live,
            database(folder, "min5.db") as hist,
        ):
            stocks.executescript("""
            CREATE TABLE stocks(code TEXT PRIMARY KEY, name, is_st);
            CREATE TABLE stock_industry(code TEXT PRIMARY KEY, name, industry_level1, industry_level2, industry_level3);
            CREATE TABLE daily_quote_snapshot(code TEXT, date TEXT, name, close, prev_close, turnover, amount, volume, volume_ratio, amplitude, total_mcap, quote_ts);
            CREATE TABLE daily_klines_final(code, date, close, change_pct, turnover, amount, source_timestamp, is_final);
            """)
            quotes.executescript("""
            CREATE TABLE snapshot_meta(id INTEGER PRIMARY KEY, batch_id);
            INSERT INTO snapshot_meta VALUES (1,1);
            CREATE TABLE live_quotes(batch_id,code TEXT,name,price,change_pct,turnover,amount,volume_raw,vwap,volume_ratio,amplitude,payload_json,quote_ts);
            """)
            live.executescript("""
            CREATE TABLE bars(code TEXT,ts TEXT,vol,close,PRIMARY KEY(code,ts));
            CREATE TABLE bar_value_seen(code TEXT,ts TEXT,captured_at TEXT,PRIMARY KEY(code,ts));
            """)
            hist.execute(
                "CREATE TABLE min5_bars(code TEXT,ts TEXT,volume,PRIMARY KEY(code,ts))"
            )
            for i, (name, code) in enumerate(CODES.items()):
                stocks.execute("INSERT INTO stocks VALUES (?,?,0)", (code, name))
                stocks.execute(
                    "INSERT INTO stock_industry VALUES (?,?,?,NULL,NULL)",
                    (code, name, ("Energy", "Software", "Retail")[i % 3]),
                )
                base = bars[name, -1, 1].close
                multiplier = cn_quote_volume_multiplier(code)
                for j, date in enumerate(dates[1:], 1):
                    stocks.execute(
                        "INSERT INTO daily_quote_snapshot VALUES (?,?,?,?,?,NULL,NULL,?,NULL,NULL,NULL,?)",
                        (
                            code,
                            date,
                            name,
                            base,
                            base,
                            (1000000 + i * 10000 + j * 1000) // multiplier,
                            date + " 15:00:00",
                        ),
                    )
                session = []
                for (ticker, day, n), b in bars.items():
                    if ticker != name:
                        continue
                    ts = dates[-day] + " " + clock(n) + ":00"
                    if day < 0:
                        hist.execute(
                            "INSERT INTO min5_bars VALUES (?,?,?)", (code, ts, b.shares)
                        )
                    elif n <= slot:
                        live.execute(
                            "INSERT INTO bars VALUES (?,?,?,?)",
                            (code, ts, b.shares, b.close),
                        )
                        live.execute(
                            "INSERT INTO bar_value_seen VALUES (?,?,?)",
                            (code, ts, instant(n).isoformat()),
                        )
                        session.append(b)
                if not session or session[-1].slot != slot:
                    continue
                price = session[-1].close
                volume = sum(b.shares for b in session)
                vwap = sum(b.shares * b.close for b in session) / volume
                quotes.execute(
                    "INSERT INTO live_quotes VALUES (1,?,?,?,?,NULL,NULL,?,?,NULL,NULL,'{}',?)",
                    (
                        code,
                        name,
                        price,
                        round(100 * (price / base - 1), 2),
                        volume // multiplier,
                        vwap,
                        instant(slot).strftime("%Y%m%d%H%M%S"),
                    ),
                )
        yield root, instant(slot)
