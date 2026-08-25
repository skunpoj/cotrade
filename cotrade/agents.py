"""The three coordinated agents — the heart of the project.

The coordination protocol is fastco.work's closed-loop rule turned into a trading
harness. Broadcasting a signal is NOT a trade. A trade happens only when a
*second, independent* agent re-derives the claim from the source and agrees, and
a *third* agent (which controls the money) checks risk limits before it acts.

  SignalAgent  — reads the feed, proposes {BUY|SELL|HOLD, symbol, reason}.
  RiskAgent    — IGNORES the signal's numbers; re-reads the feed itself and
                 recomputes the same statistic. Confirms only if its own read
                 agrees AND position/exposure limits allow. Refutes otherwise.
  Executor     — acts ONLY on a confirmed proposal, enforces paper-only, updates
                 the portfolio, and records a lesson if the trade was a mistake
                 the next run should avoid.

Each agent is a plain object with a `.step()`; a runner wires them over the Bus.
Nothing here trusts another agent's quoted price — the anti-echo rule is the
point. Strategies are deliberately simple (SMA crossover); the value on display
is the coordination, not the alpha.
"""


def sma(prices):
    return sum(prices) / len(prices) if prices else 0.0


class SignalAgent:
    name = "signal"

    def __init__(self, feed, fast=3, slow=8):
        self.feed = feed
        self.fast, self.slow = fast, slow

    def propose(self, symbol, tick):
        w = self.feed.window(symbol, tick, self.slow)
        if len(w) < self.slow:
            return {"action": "HOLD", "symbol": symbol, "reason": "warming up",
                    "fast": None, "slow": None, "price": w[-1] if w else None}
        f, s = sma(w[-self.fast:]), sma(w)
        action = "BUY" if f > s else "SELL" if f < s else "HOLD"
        return {"action": action, "symbol": symbol,
                "reason": "fast SMA %.4f %s slow SMA %.4f" % (f, ">" if f > s else "<", s),
                "fast": round(f, 4), "slow": round(s, 4), "price": w[-1]}


class RiskAgent:
    """Independent verifier + position gate. Re-derives the signal from its OWN
    feed read; never trusts the numbers in the proposal."""
    name = "risk"

    def __init__(self, feed, portfolio, fast=3, slow=8, max_units=10, tol=1e-6):
        self.feed = feed
        self.pf = portfolio
        self.fast, self.slow, self.max_units, self.tol = fast, slow, max_units, tol

    def verify(self, proposal, tick):
        sym = proposal["symbol"]
        w = self.feed.window(sym, tick, self.slow)
        # 1) INDEPENDENT recomputation — the anti-echo check.
        if len(w) < self.slow:
            mine = "HOLD"
        else:
            f, s = sma(w[-self.fast:]), sma(w)
            mine = "BUY" if f > s else "SELL" if f < s else "HOLD"
        if mine != proposal["action"]:
            return {"ok": False, "reason": "independent recompute says %s, not %s"
                    % (mine, proposal["action"]), "recomputed": mine}
        # 2) price must match to tolerance (proves same source, same tick)
        if proposal.get("price") is not None and abs(w[-1] - proposal["price"]) > self.tol:
            return {"ok": False, "reason": "quoted price %.4f != my read %.4f"
                    % (proposal["price"], w[-1]), "recomputed": mine}
        # 3) risk/position limits (this agent guards exposure)
        pos = self.pf.position(sym)
        if proposal["action"] == "BUY" and pos >= self.max_units:
            return {"ok": False, "reason": "at max position (%d)" % self.max_units,
                    "recomputed": mine}
        if proposal["action"] == "SELL" and pos <= -self.max_units:
            return {"ok": False, "reason": "at max short (%d)" % self.max_units,
                    "recomputed": mine}
        if proposal["action"] == "HOLD":
            return {"ok": False, "reason": "nothing to do (HOLD)", "recomputed": mine}
        return {"ok": True, "reason": "independently confirmed", "recomputed": mine,
                "price": w[-1]}


class Executor:
    """Holds the money. Acts ONLY on a verified proposal, paper-only."""
    name = "executor"

    def __init__(self, feed, portfolio):
        assert getattr(feed, "SIMULATED", False), \
            "Executor refuses to run against a non-simulated feed (paper-only project)"
        self.feed = feed
        self.pf = portfolio

    def execute(self, proposal, verdict, tick):
        if not verdict.get("ok"):
            return {"executed": False, "reason": verdict.get("reason")}
        sym, act = proposal["symbol"], proposal["action"]
        price = self.feed.price(sym, tick)  # executor reads price itself too
        qty = 1 if act == "BUY" else -1
        self.pf.apply(sym, qty, price)
        return {"executed": True, "symbol": sym, "action": act, "qty": qty,
                "price": price, "position": self.pf.position(sym),
                "cash": round(self.pf.cash, 2)}
