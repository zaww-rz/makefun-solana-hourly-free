"""Unit tests for the bars bot: concentration, stops, determinism."""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "vendor"))

import makefun_bars
from main import Bot

SYMBOLS = ["FARTCOIN", "JITOSOL", "POPCAT", "RAY", "SOL", "WETH", "WIF"]
HELLO = {
    "type": "hello",
    "protocol": "agent-fun/bars-replay/v1",
    "seed": "1",
    "symbols": [
        {"symbol": s, "mint": "So11111111111111111111111111111111111111112",
         "price_scale": 6, "qty_scale": 6}
        for s in SYMBOLS
    ],
    "capital": {"quote": "USDC", "quote_scale": 6, "quote_units": "10000000000"},
    "bar_interval": "1h",
    "caps": {"max_open_positions": 10, "max_orders_per_bar": 16,
             "max_weight_bps": 2500, "shorts": False, "leverage": False},
    "fees": {"fee_bps": 10, "slippage_bps": 5, "min_notional_quote_units": "1000000"},
    "warmup_bars": 0,
}


def batch(seq, closes, positions=None, cash="10000000000"):
    return {
        "type": "batch",
        "seq": seq,
        "t": seq * 3600000,
        "bars": [
            {"symbol": s, "t": seq * 3600000, "o": str(c), "h": str(c),
             "l": str(c), "c": str(c), "v": None,
             "o_depth": ["1000000000000"], "c_depth": ["1000000000000"]}
            for s, c in closes.items()
        ],
        "fills": [],
        "account": {
            "cash_quote_units": cash,
            "equity_quote_units": cash,
            "positions": positions or [],
        },
    }


def feed(bot, state, seq, closes, **kw):
    b = batch(seq, closes, **kw)
    state.apply_batch(b)
    return bot.on_batch(state, b)


def test_waits_then_concentrates_top4():
    bot, state = Bot(), makefun_bars.BarsState(HELLO)
    base = {s: 1000000 for s in SYMBOLS}
    for seq in range(12):
        assert feed(bot, state, seq, base) == []
    # SOL/WIF/RAY/WETH rise most over the lookback.
    closes = dict(base, SOL=1200000, WIF=1150000, RAY=1100000, WETH=1050000)
    orders = feed(bot, state, 12, closes)
    buys = [o for o in orders if o["side"] == "buy"]
    assert [o["symbol"] for o in buys] == ["SOL", "WIF", "RAY", "WETH"]
    # Each buy is the 25% cap of 10,000 USDC in micro units.
    assert all(o["notional_quote_units"] == 2500000000 for o in buys)


def test_stop_exit_always_fires():
    bot, state = Bot(), makefun_bars.BarsState(HELLO)
    base = {s: 1000000 for s in SYMBOLS}
    for seq in range(12):
        feed(bot, state, seq, base)
    closes = dict(base, SOL=1200000, WIF=1150000, RAY=1100000, WETH=1050000)
    feed(bot, state, 12, closes)
    pos = [{"symbol": "SOL", "qty": "2000000", "cost_quote_units": "2400000000"}]
    crashed = dict(closes, SOL=1100000)  # -8.3% from entry close 1.20
    orders = feed(bot, state, 13, crashed, positions=pos, cash="0")
    sells = [o for o in orders if o["side"] == "sell"]
    assert len(sells) == 1 and sells[0]["symbol"] == "SOL"
    assert sells[0]["max_slippage_bps"] == 10000


def test_deterministic_two_runs():
    def run_once():
        bot, state = Bot(), makefun_bars.BarsState(HELLO)
        out = []
        for seq in range(30):
            closes = {s: 1000000 + seq * (1000 * (i + 1)) for i, s in enumerate(SYMBOLS)}
            out.append(feed(bot, state, seq, closes))
        return out

    assert run_once() == run_once()


if __name__ == "__main__":
    test_waits_then_concentrates_top4()
    test_stop_exit_always_fires()
    test_deterministic_two_runs()
    print("all tests passed")
