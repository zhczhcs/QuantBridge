"""Static UI export. Only synthetic inputs can reach this path."""

from .feed import sample, clock
from .fixtures import fixture, CODES
from .screen import preset, run, INTRADAY
from .security_screen import outcome


def replay(slot):
    bars = {(b.symbol, b.day, b.slot): b for b in sample()}
    variants = {}
    with fixture(slot) as (root, now):
        for mode in ("all", "any"):
            for change in (1, 3):
                args = dict(mode=mode, conditions=preset(change))
                trace = {}
                response = run(
                    dict(args, result_view="compact"), now, root, trace=trace
                )
                rows = []
                for name, code in CODES.items():
                    row, status = trace[code]
                    ratio, vol, mean = (row.get(INTRADAY) or {}).get(
                        5, (None, None, None)
                    )
                    history = [bars.get((name, 0, i)) for i in range(1, slot + 1)]
                    evidence = dict(
                        previous_close=bars[name, -1, 1].close,
                        close=row.get("price"),
                        shares=vol,
                        mean_shares=mean,
                        bars=[
                            dict(close=b.close, shares=b.shares) if b else None
                            for b in history
                        ],
                    )
                    rows.append(
                        dict(
                            symbol=name,
                            status=status,
                            checks=[outcome(row, c) for c in args["conditions"]],
                            change_pct=row.get("change_pct"),
                            rvol=None if ratio is None else ratio / 100,
                            evidence=evidence,
                        )
                    )
                variants[f"{mode}-{change}"] = dict(
                    filters=dict(args, slot=slot), response=response, rows=rows
                )
    return dict(as_of=clock(slot), variants=variants)
