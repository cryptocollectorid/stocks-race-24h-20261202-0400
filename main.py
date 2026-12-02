"""StockSprint: a two-sleeve bot for the stocks-race-24h bars-replay race.

Sleeve 1 — Core momentum (about 50% of equity): every 240 bars, rank the
four xStocks by trailing 180-bar return and hold the single best one while
its return is positive; otherwise hold cash. Entries and exits are scaled
in/out in two tranches over two batches, the way a real desk would work an
order instead of dumping it at once. Sells settle before buys: a rotation
sells first, then buys with the proceeds two batches later.

Sleeve 2 — Dip scalps on the two volatile names (NVDAX, TSLAX, about 25% of
equity each): after a 60-bar drop of 100 bps or more, buy the dip in two
tranches; exit on a 100 bps recovery, a 100 bps stop, or after 240 bars. The
dip sleeve is the trade-count engine: on the dev window it fires about
twenty times, which is what clears the 20-trade guardrail on a quiet day.

Everything is deterministic: decisions use only the bars the harness sent.
Standard library only; the wire is owned by vendor/makefun_bars.py (a
byte-identical copy of the kit's Python SDK shim).
"""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "vendor"))
import makefun_bars

SYMBOLS = ("NVDAX", "QQQX", "SPYX", "TSLAX")
VOLATILE = ("NVDAX", "TSLAX")

# Core momentum.
CORE_LOOKBACK = 180         # bars of trailing return
CORE_REBALANCE = 240        # bars between rotations
CORE_TOPN = 1               # how many of the best names the core holds
CORE_WEIGHT_BPS = 5000      # target weight of the whole core sleeve (50% of equity)
# Dip scalps.
DIP_LOOKBACK = 60           # bars of the drop that triggers a dip buy
DIP_DROP_BPS = 100          # buy after a drop of this size
DIP_TREND_LOOKBACK = 240    # longer trend consulted by dip buys (see below)
DIP_TREND_MIN_BPS = -10000  # -100%: the trend gate is OFF — every tested gate cut the
                            # trade count below the 20-trade guardrail on a dev-like
                            # day, which costs more than the down-day saving is worth
DIP_RECOVER_BPS = 100       # exit when the price recovers this much from entry
DIP_STOP_BPS = 100          # exit when the price falls this much below entry
DIP_MAX_HOLD = 240          # bars, then exit whatever the price
DIP_WEIGHT_BPS = 2500       # target weight of one dip position (25% of equity)
# Orders.
MAX_SLIPPAGE_BPS = 500      # 5%: wide enough for 1-minute gaps, tight enough to matter
BPS = 10_000


class Bot:
    def __init__(self):
        self.closes = {s: [] for s in SYMBOLS}
        # Core sleeve: a set of symbols, rotated as a set.
        self.core_held = []         # symbols the core currently holds
        self.core_stage = "idle"    # idle | selling | buying
        self.core_target = []       # symbols the core is rotating into
        self.core_outgoing = []     # symbols being sold in this rotation
        self.core_step = 0          # tranche index within the current stage
        self.next_rebalance = CORE_LOOKBACK
        # Dip sleeve state per volatile symbol.
        self.dip = {s: {"stage": "idle", "step": 0, "entry": None, "since": 0}
                    for s in VOLATILE}

    # -- helpers ---------------------------------------------------------
    def _ret(self, sym, lookback):
        c = self.closes[sym]
        if len(c) <= lookback:
            return None
        return c[-1] / c[-1 - lookback] - 1.0

    def _buy(self, state, sym, frac_bps, cash_left):
        """A buy order for frac_bps of equity, capped by cash and weight room."""
        target = state.equity * frac_bps // BPS
        room = state.weight_room(sym)
        amt = min(target, room, cash_left)
        if amt < 1_000_000:  # below the $1 minimum notional
            return None
        return {"side": "buy", "symbol": sym,
                "notional_quote_units": int(amt),
                "max_slippage_bps": MAX_SLIPPAGE_BPS}

    def _sell_half(self, state, sym, first):
        """Sell half the position (first tranche) or the rest (second tranche)."""
        held = state.positions.get(sym)
        if held is None or held.qty <= 0:
            return None
        qty = held.qty // 2 if first else held.qty
        if qty <= 0:
            return None
        return {"side": "sell", "symbol": sym, "qty": int(qty),
                "max_slippage_bps": MAX_SLIPPAGE_BPS}

    # -- core sleeve -----------------------------------------------------
    def _core(self, state, orders, cash_left):
        k = state.seq
        if k >= self.next_rebalance and self.core_stage == "idle":
            self.next_rebalance = k + CORE_REBALANCE
            ranked = []
            for s in SYMBOLS:
                r = self._ret(s, CORE_LOOKBACK)
                if r is not None and r > 0:
                    ranked.append((r, s))
            ranked.sort(reverse=True)
            want = [s for _, s in ranked[:CORE_TOPN]]
            if want != self.core_held:
                self.core_target = want
                outgoing = [s for s in self.core_held if s not in want]
                self.core_outgoing = outgoing
                self.core_stage = "selling" if outgoing else "buying"
                self.core_step = 0
        if self.core_stage == "selling":
            for sym in self.core_outgoing:
                o = self._sell_half(state, sym, self.core_step == 0)
                if o is not None:
                    orders.append(o)
            if self.core_step == 0:
                self.core_step = 1
            else:
                self.core_held = [s for s in self.core_held if s in self.core_target]
                if self.core_target:
                    self.core_stage = "buying"
                else:
                    self.core_stage = "idle"
                    self.core_target = []
                self.core_step = 0
        elif self.core_stage == "buying":
            incoming = [s for s in self.core_target if s not in self.core_held]
            per = (CORE_WEIGHT_BPS // max(len(self.core_target), 1)) // 2
            for sym in incoming:
                o = self._buy(state, sym, per, cash_left)
                if o is not None:
                    orders.append(o)
                    cash_left -= o["notional_quote_units"]
            if self.core_step == 0:
                self.core_step = 1
            else:
                self.core_held = list(self.core_target)
                self.core_target = []
                self.core_stage = "idle"
                self.core_step = 0
        return cash_left

    # -- dip sleeve ------------------------------------------------------
    def _dip(self, state, orders, cash_left):
        for sym in VOLATILE:
            d = self.dip[sym]
            c = self.closes[sym]
            held = state.positions.get(sym)
            held_qty = held.qty if held is not None else 0
            if d["stage"] == "idle":
                # Skip while the core holds this symbol: one position per symbol.
                if held_qty > 0 and sym in self.core_held:
                    continue
                r = self._ret(sym, DIP_LOOKBACK)
                # The longer-trend gate is OFF (DIP_TREND_MIN_BPS = -10000):
                # every tested gate cut the trade count below the 20-trade
                # guardrail on a dev-like day.
                trend = self._ret(sym, DIP_TREND_LOOKBACK)
                if (r is not None and r < -DIP_DROP_BPS / BPS and held_qty == 0 and
                        (trend is None or trend > DIP_TREND_MIN_BPS / BPS)):
                    d["stage"] = "buying"
                    d["step"] = 0
                    d["entry"] = state.close(sym)
                    d["since"] = state.seq
            if d["stage"] == "buying":
                # Two equal tranches: half the target weight each.
                o = self._buy(state, sym, DIP_WEIGHT_BPS // 2, cash_left)
                if o is not None:
                    orders.append(o)
                    cash_left -= o["notional_quote_units"]
                d["step"] += 1
                if d["step"] >= 2:
                    d["stage"] = "holding"
                    d["step"] = 0
            elif d["stage"] == "holding":
                if held_qty == 0:
                    d["stage"] = "idle"
                    d["entry"] = None
                    continue
                entry = d["entry"]
                px = state.close(sym)
                if (px is not None and entry is not None and
                        (px >= entry * (1 + DIP_RECOVER_BPS / BPS) or
                         px <= entry * (1 - DIP_STOP_BPS / BPS) or
                         state.seq - d["since"] >= DIP_MAX_HOLD)):
                    d["stage"] = "selling"
                    d["step"] = 0
            if d["stage"] == "selling":
                o = self._sell_half(state, sym, d["step"] == 0)
                if o is not None:
                    orders.append(o)
                d["step"] += 1
                if d["step"] >= 2 or held_qty == 0:
                    d["stage"] = "idle"
                    d["step"] = 0
                    d["entry"] = None
        return cash_left

    # -- entry points ----------------------------------------------------
    def on_batch(self, state, batch):
        for sym in SYMBOLS:
            self.closes[sym].append(state.close(sym))
        if state.warming_up:
            return []
        orders = []
        cash_left = state.cash
        cash_left = self._core(state, orders, cash_left)
        cash_left = self._dip(state, orders, cash_left)
        return orders


def main():
    bot = Bot()
    makefun_bars.run(bot.on_batch)


if __name__ == "__main__":
    main()
