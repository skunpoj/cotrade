#!/usr/bin/env python3
"""Run one coordinated paper-trading session and print the transcript.
    python3 demo.py [--ticks N] [--seed S] [--watch]
--watch prints every closed-loop hop live (proposal -> verdict -> trade)."""
import argparse, os, sys, tempfile
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from cotrade.feed import SimFeed
from cotrade.bus import Bus
from cotrade.portfolio import Portfolio
from cotrade.runner import run

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--ticks", type=int, default=80)
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--symbols", default="AAA,BBB,CCC")
    ap.add_argument("--watch", action="store_true")
    a = ap.parse_args()
    d = tempfile.mkdtemp(prefix="cotrade-")
    feed = SimFeed(a.symbols.split(","), seed=a.seed)
    bus = Bus(d, "demo")
    print("cotrade %s  PAPER-ONLY  simulated feed(seed=%d)  bus=%s\n" % (
        __import__("cotrade").__version__, a.seed, d))
    r = run(feed, bus, Portfolio(), ticks=a.ticks,
            lessons_path=os.path.join(d, "lessons.json"),
            log=(print if a.watch else None))
    s = r["stats"]
    print("\n--- session ---")
    print("proposals            :", s["proposals"])
    print("independently confirmed:", s["confirmed"])
    print("refuted by risk agent:", s["refuted"],
          "  <- trades a lone agent would have made, that coordination stopped")
    print("trades executed      :", s["trades"])
    print("loss-lessons learned :", s["lessons"])
    print("final portfolio      :", r["portfolio"])
    print("\nfull transcript (durable, replayable): %s/bus.jsonl" % d)

if __name__ == "__main__":
    main()
