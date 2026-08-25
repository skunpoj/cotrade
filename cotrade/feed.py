"""Market feed — SIMULATED, clearly labeled. No real market data, no real money.

The whole project is paper-only. This feed is a deterministic geometric-random-
walk generator so runs are reproducible (seed in, same prices out) and CI can
assert on them. It is intentionally NOT wired to any exchange. Swapping in a real
read-only quote source would be a downstream exercise; the open-source core ships
with the simulator so nobody can point it at a live account by accident.

The important design point for THIS project is not the feed's realism — it's that
every agent reads the feed *independently*. The risk agent does not trust the
signal agent's quoted price; it reads the tick itself. That mirrors the
"independent instrument" rule: a claim is only verified when a second party
re-derives it from the source, not when it is echoed.
"""
import hashlib
import math


def _unit(seed_parts):
    """A deterministic pseudo-random float in [0,1) from the given parts —
    no global RNG (so parallel agents reading the same tick agree exactly)."""
    h = hashlib.sha256("|".join(str(p) for p in seed_parts).encode()).hexdigest()
    return int(h[:12], 16) / float(16 ** 12)


class SimFeed:
    SIMULATED = True  # a guard other modules assert on — see executor

    def __init__(self, symbols, seed=1, start=100.0, vol=0.02, drift=0.0002):
        self.symbols = list(symbols)
        self.seed = seed
        self.start = start
        self.vol = vol
        self.drift = drift

    def price(self, symbol, tick):
        """The price of `symbol` at integer `tick`. Pure function of
        (seed, symbol, tick) — any agent computing it gets the identical value,
        which is what makes independent verification meaningful here."""
        p = self.start
        for k in range(1, tick + 1):
            u = _unit([self.seed, symbol, k])
            step = self.drift + self.vol * (u - 0.5) * 2.0
            p *= math.exp(step)
        return round(p, 4)

    def window(self, symbol, tick, n):
        """The last `n` prices ending at `tick` (oldest first)."""
        lo = max(0, tick - n + 1)
        return [self.price(symbol, k) for k in range(lo, tick + 1)]

    def snapshot(self, tick):
        return {s: self.price(s, tick) for s in self.symbols}
