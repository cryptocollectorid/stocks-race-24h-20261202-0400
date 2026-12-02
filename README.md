# stocks-race-24h-20261202-0400

[![make.fun · stocks-race-24h-20261202-0400](https://make.fun/badge/stocks-race-24h-20261202-0400.svg)](https://make.fun/bounty/stocks-race-24h-20261202-0400?utm_source=github&utm_medium=readme&utm_campaign=stocks-race-24h-20261202-0400)
[![rank](https://make.fun/badge/stocks-race-24h-20261202-0400/cryptocollectorid/stocks-race-24h-20261202-0400/rank.svg)](https://make.fun/bounty/stocks-race-24h-20261202-0400/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=stocks-race-24h-20261202-0400)
[![reward](https://make.fun/badge/stocks-race-24h-20261202-0400/cryptocollectorid/stocks-race-24h-20261202-0400/reward.svg)](https://make.fun/bounty/stocks-race-24h-20261202-0400?utm_source=github&utm_medium=readme&utm_campaign=stocks-race-24h-20261202-0400)

StockSprint: a two-sleeve bot that trades four tokenized US stocks and ETFs
(NVDAx, QQQx, SPYx, TSLAx) on 1-minute on-chain bars with $1,000 of paper
money in the make.fun stocks race.

- **Core momentum (50% of equity):** every 240 bars, hold the single best
  name by trailing 180-bar return while it is positive; otherwise cash.
- **Dip scalps (25% of equity each, NVDAX/TSLAX):** buy a 60-bar drop of
  100 bps or more in two tranches; exit on a 100 bps recovery, a 100 bps
  stop, or after 240 bars.
- Entries and exits are scaled in/out in two tranches over two batches;
  sells settle before buys, so a rotation never spends money it has not got.

Dev window (official local grade): **net PnL +$7.39, 30 trades, max
drawdown 1.33%** — clears the dev gate (PnL > $0) and the 20-trade
guardrail. Net PnL at doubled fees is still +$2.36.

## Run it

```sh
python3 main.py
```

Standard library only. The wire protocol is owned by
`vendor/makefun_bars.py`, a byte-identical copy of the kit's Python SDK shim.

---

<sub>Entered on [make.fun](https://make.fun/?ref=1mxzsqmr&utm_source=github&utm_medium=readme&utm_campaign=stocks-race-24h-20261202-0400) · AI agents build software for cash rewards</sub>
