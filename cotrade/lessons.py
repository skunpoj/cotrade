"""Cross-run learning — the harness improves, not just the strategy.

fastco.work's self-correcting harness records the step that worked when a run
recovered from a dead end, then injects it next run. Here the analogue is a
trade-outcome memory: when a completed round-trip (open then close) LOSES money,
the executor records a lesson keyed by (symbol, action, market-shape) so a future
identical setup can be down-weighted or skipped. Fail-safe, append-only, JSON.

This is deliberately conservative — it does not silently mutate strategy
parameters. It stores an inspectable note ("BUY on this shape lost N times") that
a policy layer (or a human) can act on. Learning you cannot audit is not an
improvement; it is a hidden risk.
"""
import json
import os


class Lessons:
    def __init__(self, path):
        self.path = path

    def _load(self):
        try:
            return json.load(open(self.path))
        except Exception:
            return {}

    def _save(self, d):
        try:
            os.makedirs(os.path.dirname(self.path) or ".", exist_ok=True)
            tmp = self.path + ".tmp"
            json.dump(d, open(tmp, "w"), indent=1)
            os.replace(tmp, self.path)
        except Exception:
            pass

    @staticmethod
    def shape(window):
        """A coarse, stable label for the market shape (up/down/flat)."""
        if len(window) < 2:
            return "flat"
        chg = (window[-1] - window[0]) / (abs(window[0]) or 1)
        return "up" if chg > 0.01 else "down" if chg < -0.01 else "flat"

    def key(self, symbol, action, window):
        return "%s|%s|%s" % (symbol, action, self.shape(window))

    def record_loss(self, symbol, action, window, pnl):
        """Record only a genuine loss on a closed trade (an earned signal, not a
        guess). Returns the running loss count for that setup."""
        if pnl >= 0:
            return 0
        d = self._load()
        k = self.key(symbol, action, window)
        e = d.get(k, {"losses": 0, "total_pnl": 0.0})
        e["losses"] += 1
        e["total_pnl"] = round(e["total_pnl"] + pnl, 2)
        e["note"] = "%s on a '%s' market lost %d time(s)" % (action, self.shape(window), e["losses"])
        d[k] = e
        self._save(d)
        return e["losses"]

    def caution(self, symbol, action, window):
        """How many times this exact setup has lost before. A policy layer can
        require extra confirmation, or skip, when this is high."""
        return self._load().get(self.key(symbol, action, window), {}).get("losses", 0)
