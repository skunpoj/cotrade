"""Runner — drives the closed loop over the Bus, tick by tick.

Each tick, for each symbol:
  1. SignalAgent.propose  -> publish topic "proposal"
  2. RiskAgent.verify     -> publish topic "verdict"   (INDEPENDENT recompute)
  3. Executor.execute     -> publish topic "trade"     (only if verdict.ok)
  4. round-trip close     -> Lessons.record_loss on a losing exit

Every hop goes through the Bus so the transcript is a durable, replayable record
of *why* each trade happened (proposal -> independent verdict -> execution) — the
same "the log tells you why, not just what" discipline the fleet runs on. A UI or
a second process can subscribe and watch live; the run is identical whether or not
anyone is watching, because the bus is the source of truth, not the console.
"""
from .agents import SignalAgent, RiskAgent, Executor
from .portfolio import Portfolio
from .lessons import Lessons


def run(feed, bus, portfolio=None, ticks=60, lessons_path=None, log=None):
    pf = portfolio or Portfolio()
    lessons = Lessons(lessons_path) if lessons_path else None
    sig = SignalAgent(feed)
    risk = RiskAgent(feed, pf)
    ex = Executor(feed, pf)
    stats = {"proposals": 0, "confirmed": 0, "refuted": 0, "trades": 0, "lessons": 0}
    open_side = {}  # symbol -> (action, entry_price, window) of the last open

    for tick in range(feed.__dict__.get("slow", 8), ticks):
        for sym in feed.symbols:
            prop = sig.propose(sym, tick)
            bus.publish("proposal", prop)
            stats["proposals"] += 1

            verdict = risk.verify(prop, tick)
            bus.publish("verdict", {"proposal": prop, **verdict})
            if not verdict["ok"]:
                stats["refuted"] += 1
                continue
            stats["confirmed"] += 1

            result = ex.execute(prop, verdict, tick)
            bus.publish("trade", result)
            if result.get("executed"):
                stats["trades"] += 1
                # record a lesson if this trade CLOSED a prior opposite position at a loss
                if lessons and sym in open_side:
                    oact, oentry, ownd = open_side[sym]
                    if oact != prop["action"]:
                        pnl = (result["price"] - oentry) * (1 if oact == "BUY" else -1)
                        if lessons.record_loss(sym, oact, ownd, pnl):
                            stats["lessons"] += 1
                        open_side.pop(sym, None)
                    else:
                        pass  # adding to the same side
                else:
                    open_side[sym] = (prop["action"], result["price"],
                                      feed.window(sym, tick, 8))
            if log:
                log("tick %d %s: %s -> %s -> %s" % (
                    tick, sym, prop["action"],
                    "ok" if verdict["ok"] else "refuted(%s)" % verdict["reason"][:30],
                    "trade" if result.get("executed") else "-"))

    marks = feed.snapshot(ticks - 1)
    return {"stats": stats, "portfolio": pf.summary(marks), "final_tick": ticks - 1}
