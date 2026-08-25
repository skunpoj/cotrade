#!/usr/bin/env python3
"""Two processes, one bus — proof the coordination is real, not in-process.

  process A (trader): runs the closed loop, publishing proposal/verdict/trade.
  process B (watcher): a SEPARATE process that subscribes to the same bus and
                       reacts to each trade the instant the socket wakes it.

This is the same durable-log + socket-push pattern fastco.work's sessions use to
coordinate: the watcher misses nothing (durable cursor) and reacts now (push).
"""
import os, sys, time, tempfile, subprocess
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from cotrade.bus import Bus

ROLE = sys.argv[1] if len(sys.argv) > 1 else "both"
BUSDIR = sys.argv[2] if len(sys.argv) > 2 else None

def trader(busdir):
    from cotrade.feed import SimFeed
    from cotrade.portfolio import Portfolio
    from cotrade.runner import run
    bus = Bus(busdir, "trader")
    time.sleep(0.4)  # let the watcher subscribe first
    run(SimFeed(["AAA", "BBB"], seed=7), bus, Portfolio(), ticks=30,
        lessons_path=os.path.join(busdir, "lessons.json"))
    bus.publish("control", {"done": True})

def watcher(busdir):
    bus = Bus(busdir, "watcher")
    seen = {"proposal": 0, "verdict": 0, "trade": 0, "refuted": 0}
    print("[watcher pid %d] subscribed to bus, waiting for live pushes..." % os.getpid())
    while True:
        bus.wait(timeout=5.0)
        done = False
        for msg in bus.drain():
            t = msg["topic"]
            if t in seen:
                seen[t] += 1
            if t == "verdict" and not msg["payload"].get("ok"):
                seen["refuted"] += 1
            if t == "trade" and msg["payload"].get("executed"):
                p = msg["payload"]
                print("[watcher] woke on push -> %s %s @ %.4f (pos %d)" % (
                    p["action"], p["symbol"], p["price"], p["position"]))
            if t == "control" and msg["payload"].get("done"):
                done = True
        if done:
            break
    print("[watcher] trader finished. observed independently over the bus: "
          "%d proposals, %d verdicts (%d refuted), %d trades" % (
          seen["proposal"], seen["verdict"], seen["refuted"], seen["trade"]))

if ROLE == "trader":
    trader(BUSDIR)
elif ROLE == "watcher":
    watcher(BUSDIR)
else:
    d = tempfile.mkdtemp(prefix="cotrade-live-")
    print("bus:", d, "\n")
    w = subprocess.Popen([sys.executable, __file__, "watcher", d])
    time.sleep(0.2)
    t = subprocess.Popen([sys.executable, __file__, "trader", d])
    t.wait(); w.wait()
