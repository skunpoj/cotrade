import os, sys, tempfile
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from cotrade.feed import SimFeed
from cotrade.bus import Bus
from cotrade.portfolio import Portfolio
from cotrade.agents import SignalAgent, RiskAgent, Executor
from cotrade.runner import run

def test_feed_deterministic():
    f = SimFeed(["AAA"], seed=7)
    assert f.price("AAA", 20) == SimFeed(["AAA"], seed=7).price("AAA", 20)
    assert f.price("AAA", 20) != SimFeed(["AAA"], seed=8).price("AAA", 20)

def test_risk_refutes_echoed_wrong_price():
    f = SimFeed(["AAA"], seed=3); pf = Portfolio()
    risk = RiskAgent(f, pf)
    good = SignalAgent(f).propose("AAA", 15)
    if good["action"] == "HOLD": good["action"] = "BUY"
    tampered = dict(good, price=(good["price"] or 100) + 5.0)
    v = risk.verify(tampered, 15)
    assert v["ok"] is False and "price" in v["reason"]

def test_risk_refutes_wrong_action():
    f = SimFeed(["AAA"], seed=3); pf = Portfolio()
    risk = RiskAgent(f, pf)
    p = SignalAgent(f).propose("AAA", 15)
    flipped = dict(p, action=("SELL" if p["action"] == "BUY" else "BUY"))
    v = risk.verify(flipped, 15)
    assert v["ok"] is False and "recompute" in v["reason"]

def test_executor_refuses_nonsim_feed():
    class RealFeed: symbols = ["AAA"]
    try:
        Executor(RealFeed(), Portfolio()); assert False
    except AssertionError as e:
        assert "paper-only" in str(e)

def test_position_limit_gate():
    f = SimFeed(["AAA"], seed=3); pf = Portfolio()
    pf.positions["AAA"] = 10
    v = RiskAgent(f, pf, max_units=10).verify(
        {"action": "BUY", "symbol": "AAA", "price": f.price("AAA", 15)}, 15)
    assert v["ok"] is False and "max" in v["reason"]

def test_bus_durable_and_filtered():
    d = tempfile.mkdtemp()
    a = Bus(d, "a"); b = Bus(d, "b")
    a.publish("proposal", {"x": 1}); a.publish("trade", {"y": 2})
    got = b.drain(topics=["trade"])
    assert len(got) == 1 and got[0]["payload"]["y"] == 2
    assert b.drain() == []

def test_full_run_closed_loop():
    d = tempfile.mkdtemp()
    f = SimFeed(["AAA", "BBB"], seed=5)
    bus = Bus(d, "runner")
    r = run(f, bus, ticks=50, lessons_path=os.path.join(d, "lessons.json"))
    s = r["stats"]
    assert s["trades"] <= s["confirmed"]
    assert s["proposals"] == s["confirmed"] + s["refuted"]
    tr = Bus(d, "reader").drain()
    assert any(m["topic"] == "verdict" for m in tr)
    print("stats:", s, "| equity:", r["portfolio"]["equity"])

if __name__ == "__main__":
    fns = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    for fn in fns:
        fn(); print("  PASS", fn.__name__)
    print("ALL %d PASSED" % len(fns))
