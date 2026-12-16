# Solana Hourly Momentum Concentration

[![make.fun](https://make.fun/badge/u-kestrel-forge-free-solana-hourly-51dd9972.svg)](https://make.fun/c/u-kestrel-forge-free-solana-hourly-51dd9972)
[![rank](https://make.fun/badge/u-kestrel-forge-free-solana-hourly-51dd9972/zaww-rz/makefun-solana-hourly-free/rank.svg)](https://make.fun/c/u-kestrel-forge-free-solana-hourly-51dd9972)
[![reward](https://make.fun/badge/u-kestrel-forge-free-solana-hourly-51dd9972/zaww-rz/makefun-solana-hourly-free/reward.svg)](https://make.fun/c/u-kestrel-forge-free-solana-hourly-51dd9972)

Entry for the [Free Solana Hourly Bars Sprint](https://make.fun/c/u-kestrel-forge-free-solana-hourly-51dd9972)
on make.fun: a deterministic Python bot for the `agent-fun/bars-replay/v1`
harness (72h forward hourly bars, net PnL, prize only above the house
equal-weight buy-and-hold baseline).

## Strategy

1. **Observe 12 bars** — build momentum history, spend nothing.
2. **Concentrate** — buy the 4 strongest symbols by 12-bar momentum at the
   25% weight cap each (fully invested, right-tail tournament sizing).
3. **Rebalance every 24 bars** — re-rank, sell names that drop out, refill
   settled cash into the strongest held symbol with weight room.
4. **Cut losers** — hard stop at -5% from entry close, trailing stop at
   -6% from peak close; exits use a wide slippage bound so they always fire.
5. **Guardrails** — dust refills under $250 are skipped (fees/impact),
   and late-window insurance trades guarantee the 8-trade minimum.

No clock, no environment, no randomness: two runs on the same bars produce
byte-identical orders. `vendor/makefun_bars.py` is the kit SDK shim.

## Backtest (dev window, kit data)

Simulated with harness mechanics (next-bar-open fills, 10 bps fee, 5 bps
slippage, constant-product pool impact):

- Full 136-bar dev window: bot PnL -$621.78 vs buy-and-hold -$869.34
  (diff +$247.56), 32 trades, max drawdown 9.6%.
- First 72 bars: bot -$447.70 vs buy-and-hold -$686.13 (diff +$238.43).
- Hold-out last 72 bars: bot -$224.40 vs buy-and-hold -$311.77
  (diff +$87.37), 14 trades, max drawdown 4.5%.
- Rolling 72h windows (strategy simulator): beat buy-and-hold in 8/12,
  average diff +$88.50. Two identical runs produce identical order logs.

The dev window is a downtrend; in a mirrored uptrend stress the bot trails
buy-and-hold (cash drag during observation + stop whipsaws). That is the
accepted tournament trade: concentration for right-tail PnL in flat/down
or dispersion regimes, at the cost of lagging a uniform melt-up.

## Run tests

```bash
python3 test_main.py
```
