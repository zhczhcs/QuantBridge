# QuantBridge

**An explainable stock screener for AI tools.** Replay a simulated session, change the filters and inspect the five-minute bars behind each result.

[**Open the interactive replay →**](https://zhczhcs.github.io/QuantBridge/) · [中文说明](README.zh-CN.md) · [Screening logic](quantbridge/screen.py) · [Tests](tests/test_screen.py)

[![QuantBridge replay showing a price chart, volume, twelve symbols and the evidence for AURX](docs/preview.png)](https://zhczhcs.github.io/QuantBridge/)

## What does a missing bar change?

Imagine asking an assistant, *“Which stocks are up at least 1% and trading at 1.3 times their normal volume by this time of day?”* One feed reports shares, another reports lots, and some bars never arrive. A simple yes/no filter can silently discard candidates.

Try this in the [replay](https://zhczhcs.github.io/QuantBridge/):

1. Select **ELMR**, drag the clock to **10:25**, then advance five minutes. The 10:30 bar is missing. At 10:35 the price returns, but cumulative volume is still incomplete.
2. Select **JUNO** at **11:30**. Today’s bars are present. A gap in a previous session prevents a valid comparison. Expand **Source bars & same-time totals** to find the missing baseline.
3. Choose **View tool call** to see the exact arguments and compact response for the current filters. The clock controls what data is visible to the calculation.

At 11:30 the default screen returns **3 matches, 6 misses and 3 unknowns**. All symbols and prices are synthetic. The example thresholds are for exploring the software.

## From bars to a tool response

```mermaid
flowchart LR
    A["Two simulated feeds"] --> B["Normalise lots and shares"]
    B --> C["Cut off at replay time"]
    C --> D["Align five prior sessions"]
    D --> E{"Complete inputs?"}
    E -->|No| F["Unknown + reason"]
    E -->|Yes| G["Apply both thresholds"]
    G --> H["Match or miss"]
    H --> I["JSON result"]
    F --> I
    I --> J["HTTP tool"]
    I --> K["Static replay"]
```

| Decision | Implementation |
| --- | --- |
| Units | [Feed adapter](quantbridge/feed.py) converts each synthetic lot to 100 shares before aggregation. |
| Time | Compare cumulative volume through the selected slot with the mean through **the same slot** in five prior sessions. Later bars in the current session are excluded. |
| Thresholds | Price change uses the previous close. Both metrics are rounded to two decimals before applying inclusive minimums. |
| Missing data | Incomplete inputs take precedence over a failed filter. A missing current bar, session gap, incomplete history or zero baseline produces an explicit reason. |
| Evidence | Compact responses report status, metrics and issues. Set `detail` to `true` for raw volumes, units, converted shares, price bars and prior totals. |

For example, at 11:30 **AURX** has 1,203,700 shares traded against a five-session mean of 666,080. Its relative volume is **1.81×**. With a **+3.89%** change it passes both default filters.

## Run locally

Python 3.11+ with the standard library. No account, market feed, model or API key required.

```bash
git clone https://github.com/zhczhcs/QuantBridge.git
cd QuantBridge
python -m quantbridge screen
python -m quantbridge serve
```

Open [localhost:8765](http://127.0.0.1:8765/). For a browser-only demo, open [docs/index.html](docs/index.html) from your local checkout. The browser reads a precomputed replay and applies the selected thresholds locally. GitHub Pages does not host the Python server.

### Connect an assistant

`GET /tool` returns a function name, description and argument schema. An assistant can use the schema to propose arguments. The host passes the arguments object to `POST /screen` and returns the result to the assistant. This repository implements the tool and validation. It does not run a language model or place orders.

```bash
curl http://127.0.0.1:8765/tool
curl -H 'Content-Type: application/json' \
  -d '{"slot":12,"min_change_pct":1,"min_rvol":1.3,"detail":true}' \
  http://127.0.0.1:8765/screen
```

Slots 1–24 cover 09:35–11:30. A slot denotes the end of a completed five-minute bar. Unknown keys, invalid types and out-of-range thresholds return HTTP 400. The server listens on loopback only.

A tool consumer should report coverage alongside matches. For example, this compact row explains why JUNO cannot be classified at 11:30:

```json
{"symbol":"JUNO","change_pct":3.92,"rvol":null,"issues":["incomplete_history"],"status":"unknown"}
```

### Reproduce the demo

```bash
python -m quantbridge export
python -m unittest discover -s tests -v
```

The [test suite](tests/test_screen.py) checks unit conversion, missing bars, zero baselines, response validation, replay consistency and whether future data changes an earlier result. [GitHub Actions](.github/workflows/tests.yml) runs the suite on Python 3.11 and 3.12.

## Scope

This is a self-contained demonstration of market-data processing and AI tool integration. The session calendar, lot size and feed gaps are controlled examples. No broker connection, live quotes, portfolio, trading strategy or investment performance is included.
