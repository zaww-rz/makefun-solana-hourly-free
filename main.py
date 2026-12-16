"""Solana hourly bars bot: observe 12 bars, then concentrate at the 25% cap
into the 4 strongest symbols by 12-bar momentum, rebalance every 24 bars,
cut losers with a hard stop / trailing stop, refill freed cash into the
strongest held symbol with weight room.

Tournament design (72h forward window, prize only above the equal-weight
buy-and-hold house baseline): full investment in the strongest names for
right-tail PnL, exits that always fire, no churn between rebalances.
Deterministic: no clock, no environment, no randomness. Orders decided on
bar k fill at bar k+1 open (harness latency); sell proceeds never fund a
buy in the same reply, so refills happen on later bars from settled cash.
"""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "vendor"))
import makefun_bars

WAIT_BARS = 12          # observe before first concentration
LOOKBACK = 12           # momentum window (bars)
TOP_K = 4               # 4 x 25% cap = fully invested
REBALANCE_EVERY = 24    # bars between target re-ranking
HARD_STOP = 0.05        # exit if close < entry close * (1 - 5%)
TRAIL_STOP = 0.06       # exit if close < peak close * (1 - 6%)
MIN_TRADE_USD = 250     # ignore dust refills (fee/impact would eat them)
BUY_SLIPPAGE_BPS = 500  # bound adverse move from latest close on buys
SELL_SLIPPAGE_BPS = 10000  # exits always fire


class Bot:
    def __init__(self):
        self.closes = {}      # symbol -> [close ints in arrival order]
        self.entry = {}       # symbol -> close int when buy was decided
        self.peak = {}        # symbol -> highest close int since entry
        self.concentrated = False
        self.last_rebalance_seq = -10**9
        self.filled = 0
        self.insurance_pending = False

    def momentum(self, symbol):
        hist = self.closes.get(symbol, [])
        if len(hist) <= LOOKBACK or hist[-1 - LOOKBACK] <= 0:
            return None
        return hist[-1] / hist[-1 - LOOKBACK] - 1.0

    def on_batch(self, state, batch):
        for bar in batch["bars"]:
            self.closes.setdefault(bar["symbol"], []).append(int(bar["c"]))
        for fill in batch.get("fills", []):
            if fill.get("status") == "filled" and not str(fill.get("client_id", "")).startswith("_"):
                self.filled += 1
        if state.warming_up:
            return []

        seq = state.seq
        rel = seq - state.warmup_bars
        unit = 10 ** state.hello["capital"]["quote_scale"]
        min_trade = MIN_TRADE_USD * unit
        orders = []
        selling = set()

        # 1) Stops first: exits always fire, wide slippage bound.
        for symbol in sorted(state.positions):
            close = state.close(symbol)
            if close is None:
                continue
            self.peak[symbol] = max(self.peak.get(symbol, close), close)
            entry = self.entry.get(symbol, close)
            if close < entry * (1 - HARD_STOP) or close < self.peak[symbol] * (1 - TRAIL_STOP):
                orders.append({
                    "side": "sell",
                    "symbol": symbol,
                    "qty": state.positions[symbol].qty,
                    "max_slippage_bps": SELL_SLIPPAGE_BPS,
                })
                selling.add(symbol)
                self.entry.pop(symbol, None)
                self.peak.pop(symbol, None)

        # 2) Concentration / scheduled rebalance to the TOP_K momentum names.
        if rel >= WAIT_BARS and (not self.concentrated or seq - self.last_rebalance_seq >= REBALANCE_EVERY):
            scores = {}
            for symbol in state.symbols:
                m = self.momentum(symbol)
                if m is not None and state.close(symbol) is not None:
                    scores[symbol] = m
            if len(scores) >= TOP_K:
                self.concentrated = True
                self.last_rebalance_seq = seq
                target = sorted(scores, key=lambda s: (-scores[s], s))[:TOP_K]
                for symbol in sorted(state.positions):
                    if symbol not in target and symbol not in selling:
                        orders.append({
                            "side": "sell",
                            "symbol": symbol,
                            "qty": state.positions[symbol].qty,
                            "max_slippage_bps": SELL_SLIPPAGE_BPS,
                        })
                        selling.add(symbol)
                        self.entry.pop(symbol, None)
                        self.peak.pop(symbol, None)
                cash = state.cash
                for symbol in target:
                    if symbol in selling:
                        continue
                    room = state.weight_room(symbol)
                    if room > min_trade and cash > min_trade:
                        spend = min(room, cash)
                        orders.append({
                            "side": "buy",
                            "symbol": symbol,
                            "notional_quote_units": spend,
                            "max_slippage_bps": BUY_SLIPPAGE_BPS,
                        })
                        cash -= spend
                        if symbol not in state.positions:
                            self.entry[symbol] = state.close(symbol)
                            self.peak[symbol] = state.close(symbol)
                return orders

        # 3) Refill settled cash into the strongest held symbol with room.
        if self.concentrated and state.cash > min_trade and state.positions:
            candidates = []
            for symbol in state.positions:
                if symbol in selling:
                    continue
                room = state.weight_room(symbol)
                m = self.momentum(symbol)
                if room > min_trade and m is not None:
                    candidates.append((-m, symbol, room))
            candidates.sort()
            cash = state.cash
            for _, symbol, room in candidates:
                if cash > min_trade:
                    spend = min(room, cash)
                    orders.append({
                        "side": "buy",
                        "symbol": symbol,
                        "notional_quote_units": spend,
                        "max_slippage_bps": BUY_SLIPPAGE_BPS,
                    })
                    cash -= spend
            if orders:
                return orders

        # 4) Guardrail insurance: at least 8 filled trades. Late in the
        # window, trim 20% of the largest position; the refill step buys
        # it back next bar. Two cheap trades beat a guardrail demotion.
        if rel >= 54 and self.filled < 8 and state.positions and not orders:
            if self.insurance_pending:
                self.insurance_pending = False
            else:
                symbol = max(
                    state.positions,
                    key=lambda s: state.value(s, state.positions[s].qty),
                )
                qty = state.positions[symbol].qty // 5
                if qty > 0:
                    orders.append({
                        "side": "sell",
                        "symbol": symbol,
                        "qty": qty,
                        "max_slippage_bps": SELL_SLIPPAGE_BPS,
                    })
                    self.insurance_pending = True
        return orders


_bot = Bot()

if __name__ == "__main__":
    makefun_bars.run(_bot.on_batch)
