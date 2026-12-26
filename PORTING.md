# Source map

The public package retains selected functions from the research platform. Module imports are local, source labels are generic and the caller supplies the clock and data directory.

| File | Retained implementation | Public boundary |
| --- | --- | --- |
| [security_screen.py](quantbridge/security_screen.py) | CN catalog and snapshot selection, volume units, live metrics, criteria, outcome, sorting, pagination and compact results | Nine filter fields. US, theme and private factor branches removed. Optional trace records the decision for each row before pagination. Comparison operators come from the original strategy engine. |
| [screen_relative_volume.py](quantbridge/screen_relative_volume.py) | Prior sessions, baselines, daily and intraday comparisons, capture-time checks | CN path only |
| [market_calendar.py](quantbridge/market_calendar.py) and [cn_minute_macd.py](quantbridge/cn_minute_macd.py) | Trading dates, session phases and bar boundaries | 2026 CN calendar and the slots function only |
| [decision_brief.py](quantbridge/decision_brief.py) | Market and instrument summaries, last final bars, news and moving averages. Argument parsing from the platform CLI | Account, strategy and extended-hours sections excluded |

The public adapters are [screen.py](quantbridge/screen.py), [__main__.py](quantbridge/__main__.py) and [replay.py](quantbridge/replay.py). The synthetic [feed](quantbridge/feed.py) and [fixture builder](quantbridge/fixtures.py) supply inputs. Run `python -m quantbridge export` to rebuild the static replay from those inputs.

## Local inputs

```bash
python -m quantbridge screen --data-dir ./private --as-of 2026-06-12T11:30:00+08:00 --where intraday_relative_volume gte 5:130
```

Supply an existing directory and a timezone-aware timestamp. Use a point-in-time copy with these tables. The [fixture builder](quantbridge/fixtures.py) contains executable CREATE TABLE statements and example rows.

| File | Tables | Content |
| --- | --- | --- |
| stock_monitor.db | stocks, stock_industry, daily_quote_snapshot, daily_klines_final | Six-digit codes, classifications and completed dates |
| live_quotes.db | snapshot_meta, live_quotes | Current batch, quote_ts as YYYYMMDDHHMMSS, raw volume in shares for 688/689 and lots of 100 otherwise in this feed |
| live_minutes.db | bars, bar_value_seen | Five-minute bars in shares, local bar-end timestamps and ISO capture times with offset |
| min5.db | min5_bars | Historical five-minute volume in shares |

The engine opens these files read-only. An as-of time cannot restore overwritten batches. Only the CLI accepts paths. Keep local snapshots and output outside tracked files.

Use `python -m quantbridge brief` with a JSON object on standard input to summarize selected market sections. For example:

```json
{"sections":{"minute_bars":{"status":"ok","data":{"items":[{"close":12,"is_final":true},{"close":13,"is_final":false}]}}}}
```

The summary selects the completed bar at 12. Review any local output before sharing it. The summarizer retains fields such as news URLs and source names.

## Verification scope

During extraction, the original screening and volume functions and the public engine returned identical compact objects for 288 synthetic queries (24 timestamps × two modes × six query sets). Both runs shared the public field allowlist, sanitized source metadata, calendar and fixtures. The queries covered two price and volume thresholds, daily volume, industry, MA20 with VWAP, and paginated volume ranking. This checks the retained paths only. The private source and comparison harness are excluded.

The [public tests](tests/test_screen.py) independently check rolling sums, incomplete windows, late captures, read-only databases, pagination, summaries and replay consistency.
