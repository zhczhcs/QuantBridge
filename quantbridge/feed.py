"""Generate two fictional feeds with different units and deliberate gaps."""

from dataclasses import dataclass
from math import sin, cos

SYMBOLS = (
    "AURX",
    "BRIX",
    "CYLO",
    "DUNE",
    "ELMR",
    "FLUX",
    "GROV",
    "HILO",
    "IONX",
    "JUNO",
    "KITE",
    "LUMA",
)
SLOTS = 24
LOOKBACK = 5


@dataclass(frozen=True)
class Bar:
    symbol: str
    day: int  # 0 is today, -1 is the previous session
    slot: int
    close: float
    volume: int
    unit: str

    @property
    def shares(self):
        return self.volume * {"shares": 1, "lots": 100}[self.unit]


def clock(slot):
    minutes = 9 * 60 + 30 + slot * 5
    return f"{minutes // 60:02d}:{minutes % 60:02d}"


def sample():
    """Prices are simulated. The first bar ends at 09:35. No network I/O."""
    for i, symbol in enumerate(SYMBOLS):
        base = 27 + i * 8.31
        drift = (3.8, 2.9, -1.5, 1.4, 2.5, -2.6, 2.1, 0.1, 1.2, 4.1, -0.5, 2.6)[i]
        activity = (1.8, 1.45, 0.85, 1.1, 1.7, 1.1, 1.6, 0.95, 1.4, 2.1, 0.8, 1.5)[i]
        for day in range(-LOOKBACK, 1):
            for slot in range(1, SLOTS + 1):
                if symbol == "ELMR" and day == 0 and slot == 12:
                    continue  # interrupted feed
                if symbol == "JUNO" and day == -2 and slot == 23:
                    continue  # incomplete historical baseline
                if symbol == "LUMA" and day == 0 and slot > 21:
                    continue  # stale quote
                move = (
                    drift * slot / SLOTS
                    + 0.44 * sin(slot * 0.63 + i)
                    + 0.22 * cos(slot * 2 + i)
                )
                price = base * (1 + move / 100) if day == 0 else base
                lots = round(
                    (200 + 23 * i)
                    * (1.5 + cos(slot / 6) / 2)
                    * (activity if day == 0 else 1)
                    * (1 + 0.14 * sin(i + slot + day))
                )
                unit = "lots" if (i + day) % 2 else "shares"
                yield Bar(
                    symbol,
                    day,
                    slot,
                    round(price, 2),
                    lots if unit == "lots" else lots * 100,
                    unit,
                )
