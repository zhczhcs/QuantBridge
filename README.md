# QuantBridge

[Interactive replay](https://zhczhcs.github.io/QuantBridge/) · [Source map](PORTING.md) · [Tests](https://github.com/zhczhcs/QuantBridge/actions/workflows/tests.yml) · [中文](README.zh-CN.md)

QuantBridge extracts the A-share screener and market snapshot summaries from a private research platform. It turns structured questions into read-only SQLite queries and returns the values, timestamps and coverage behind each result. A model can call the tool without reading every bar.

[![Explore the synthetic morning session](docs/preview.png)](https://zhczhcs.github.io/QuantBridge/)

## What happens when a feed goes quiet?

At 11:30, **JUNO** is up 3.92%. One of the five prior sessions has a missing bar in the comparison window. Can it pass a screen for a gain of at least 1% and relative volume of at least 1.3×?

- **Both (AND)** returns unknown. The price passes but the volume comparison is unavailable.
- **Either (OR)** returns a match. The price alone settles the question.

Try switching the mode in the replay. **View tool call** shows the arguments and the Python engine’s compact response. The page replays 96 precomputed queries against 12 synthetic instruments. Numeric identifiers may coincide with listed securities. All quotes and names are fictional.

## Run locally

Python 3.11 or 3.12, standard library only. Run from the repository root.

```bash
python -m quantbridge screen
python -m quantbridge screen --where change_pct gte 1 --where intraday_relative_volume gte 5:130
python -m quantbridge screen --where above_min5_ma20 eq true
python -m quantbridge serve
python -m unittest discover -s tests -v
```

Open http://127.0.0.1:8765/ after starting the server. Use `GET /tool` for the schema and `POST /screen` for JSON queries against temporary synthetic databases. Stop the server with Ctrl+C.

```json
{"slot":24,"mode":"all","conditions":[
  {"field":"change_pct","op":"gte","value":1},
  {"field":"intraday_relative_volume","op":"gte","value":{"days":5,"percent":130}}
]}
```

For **AURX**, the last three five-minute bars total 110,700 shares. The same window averaged 68,640 shares across five prior sessions. The engine returns 161.2762% (about 1.61×). It reports missing comparisons separately from a measured zero.

## Inside the query

```mermaid
flowchart LR
    Q[Tool arguments] --> V[Validate conditions]
    V --> S[Read snapshot]
    D[(SQLite)] --> S
    S --> W[Time and unit checks]
    W --> C[Evaluate each condition]
    C --> R[Rank and paginate]
    R --> J[Compact JSON]
    C --> T[Fixture trace]
    T --> P[Static replay]
```

The [source map](PORTING.md) describes the extracted functions, input schema and checks against the private implementation. The CLI also accepts [local snapshots](PORTING.md#local-inputs). The bundled calendar covers 2026 only. Live collection, account access, model execution, proprietary strategies and order placement are outside this release.
