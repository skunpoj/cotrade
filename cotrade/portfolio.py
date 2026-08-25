"""Paper portfolio — positions, cash, mark-to-market. No real money, ever."""
import json
import os


class Portfolio:
    def __init__(self, cash=10000.0, path=None):
        self.cash = float(cash)
        self.positions = {}   # symbol -> units (may be negative = short)
        self.avg = {}         # symbol -> average entry price
        self.path = path

    def position(self, symbol):
        return self.positions.get(symbol, 0)

    def apply(self, symbol, qty, price):
        """Buy (+qty) or sell (-qty) `qty` units at `price`. Paper cash moves."""
        self.cash -= qty * price
        prev = self.positions.get(symbol, 0)
        new = prev + qty
        # track a simple average entry for the current side
        if prev == 0 or (prev > 0) == (qty > 0):
            tot_cost = self.avg.get(symbol, 0.0) * abs(prev) + price * abs(qty)
            self.avg[symbol] = tot_cost / max(1, abs(new)) if new else 0.0
        self.positions[symbol] = new
        if new == 0:
            self.avg.pop(symbol, None)
        if self.path:
            self.save()

    def equity(self, marks):
        """Cash plus mark-to-market of all open positions at `marks` prices."""
        mv = sum(self.positions.get(s, 0) * marks.get(s, 0.0) for s in self.positions)
        return round(self.cash + mv, 2)

    def summary(self, marks):
        return {"cash": round(self.cash, 2), "positions": dict(self.positions),
                "equity": self.equity(marks)}

    def save(self):
        tmp = self.path + ".tmp"
        with open(tmp, "w") as f:
            json.dump({"cash": self.cash, "positions": self.positions, "avg": self.avg}, f)
        os.replace(tmp, self.path)
