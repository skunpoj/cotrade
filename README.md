# cotrade — coordinated AI paper-trading over a real-time bus

**Paper-only. Simulated feed. No real money, no exchange keys, ever.** The point
of this project is not alpha — it is a small, auditable demonstration of a
**multi-agent coordination protocol** where a trade only happens when an
independent agent *re-derives and confirms* it, not when one agent simply says so.

It is the coordination discipline a fleet of AI agents at
[fastco.work](https://fastco.work) runs on, distilled into ~600 lines with zero
dependencies (Python standard library only).

## The idea: broadcasting a signal is not a trade

Most "AI trading bot" demos are one model emitting orders. The failure mode is
obvious in hindsight: one confident-but-wrong output moves money. cotrade splits
the decision across three agents that do not trust each other's words:

```
 SignalAgent  reads the feed → proposes  {BUY|SELL|HOLD, symbol, price, reason}
      │  (bus topic: proposal)
      ▼
 RiskAgent    IGNORES the proposal's numbers → re-reads the feed itself,
              recomputes the same statistic, checks position/exposure limits.
              Confirms only if its OWN read agrees. Refutes otherwise.
      │  (bus topic: verdict)
      ▼
 Executor     acts ONLY on a confirmed verdict. Enforces paper-only. Records a
              lesson if a closed trade lost, so the next run can down-weight it.
      │  (bus topic: trade)
      ▼
 durable transcript (bus.jsonl) — every proposal, verdict, and trade, replayable
```

Two rules carried over from running real agent fleets:

1. **Independent verification, not an echo.** The risk agent never uses the price
   or the signal the proposer quoted. It reads the source itself. A proposal that
   lies about its price, or flips its action, is refuted — there are tests for
   exactly this. (A claim gains no truth by being repeated; it gains truth by a
   second party re-deriving it from the source.)
2. **The log tells you *why*, not just *what*.** Every hop goes through a durable,
   replayable bus, so a trade is always traceable to the proposal and the
   independent verdict that authorized it.

## The bus

`cotrade/bus.py` is a two-channel coordinator, no broker, no dependencies:

- **Durable**: an append-only JSONL log with a per-subscriber cursor. A message
  sent while a subscriber was down is delivered on its next `drain()` — nothing
  is missed.
- **Push**: a Unix-datagram nudge wakes a live subscriber *now* (`wait()`),
  instead of waiting for its next poll.

A subscriber loops `wait()` → `drain()`: it reacts immediately to a push yet still
catches up on anything it missed. A durable log without push reacts late; a socket
without a log loses messages sent while a peer was down — you want both.

## Run it

```bash
python3 demo.py --watch                 # one session, every hop printed live
python3 demo.py --ticks 200 --seed 42   # a longer run
python3 live_demo.py                     # TWO processes: one trades, one watches
                                         # over the bus in real time
python3 tests/test_coordination.py       # the test suite (7 tests, incl. anti-echo)
```

Example session summary:

```
proposals               : 84
independently confirmed : 65
refuted by risk agent   : 19   <- trades a lone agent would have made,
                                   that coordination stopped
trades executed         : 65
loss-lessons learned    : 4
```

The 19 refutes are the whole point — those are orders a single-agent bot would
have sent, caught by an independent second read before any (paper) money moved.

## Safety by construction

- `SimFeed.SIMULATED = True`; `Executor` **refuses to start against a feed that
  isn't the simulator** (a test asserts this). There is no exchange adapter in the
  repo — pointing it at a live account is not a config flip, it is code you would
  have to write and own.
- Positions and cash are a paper ledger in memory / a JSON file. No network I/O to
  any market.
- The learning layer (`lessons.py`) records **inspectable** notes ("BUY on an 'up'
  market lost 3 times"), never silently mutating strategy parameters — learning you
  can't audit is a hidden risk, not an improvement.

## Layout

```
cotrade/
  bus.py         durable log + socket-push wake
  feed.py        deterministic SIMULATED market (seed in → same prices out)
  agents.py      SignalAgent · RiskAgent (independent verifier) · Executor
  portfolio.py   paper ledger: positions, cash, mark-to-market
  lessons.py     cross-run loss memory (auditable, append-only)
  runner.py      the closed loop, tick by tick, over the bus
demo.py          one-process session
live_demo.py     two processes coordinating over the bus in real time
tests/           7 tests incl. the anti-echo refutations
```

## What this is NOT

Not investment advice, not a trading strategy worth money, not connected to any
market. The SMA-crossover strategy is deliberately trivial so the coordination is
what's on display. Fork it, bring a real (read-only) quote source and a real
strategy if you like — but the executor's paper-only guard is there on purpose.

MIT licensed.
