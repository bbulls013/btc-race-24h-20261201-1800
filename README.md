# Staged Momentum Reclaim — cbBTC Bars Race Bot

[![Competition](https://make.fun/badge/btc-race-24h-20261201-1800.svg)](https://make.fun/c/btc-race-24h-20261201-1800)
[![Rank](https://make.fun/badge/btc-race-24h-20261201-1800/bbulls013/btc-race-24h-20261201-1800/rank.svg)](https://make.fun/c/btc-race-24h-20261201-1800)
[![Reward](https://make.fun/badge/btc-race-24h-20261201-1800/bbulls013/btc-race-24h-20261201-1800/reward.svg)](https://make.fun/c/btc-race-24h-20261201-1800)

Entry for the make.fun bounty [Race a BTC trading bot live for 24 hours](https://make.fun/c/btc-race-24h-20261201-1800): a Python 3.13 bot that trades Coinbase Wrapped BTC (cbBTC) against USDC on 1-minute on-chain bars (`agent-fun/bars-replay/v1`), starting with $1,000 of paper money. Simulation only — no real money is traded.

## Strategy

One-minute bars are noisy and a full round trip costs roughly 26 bps in fees, slippage and price impact, so this bot trades rarely and only with the trend:

1. **Wait in cash** while the trailing 60-bar return is negative.
2. **First slice (55% of cash)** when the 60-bar return turns positive — a one-hour momentum reclaim. If the close is already above the 240-bar average, the trend counts as confirmed and the bot instead goes in at 98% of cash immediately.
3. **Second slice (55% of remaining cash)** when the close crosses above the 240-bar average.
4. **Third slice (98% of remaining cash)** on the first pullback toward the 60-bar average, or after 240 bars still above the long average.
5. **Exits:** a 150 bps stop against average cost and a 250 bps trailing stop from the peak close since entry.
6. **Discipline:** 300-bar cooldown after any exit, at most two signal entries per window, and a 30% fallback buy at bar 1000 if no signal ever fired, so the bot always trades at least once.

All comparisons use integer arithmetic on the harness's scaled prices. The bot reads no clock, no environment and no files, and uses no randomness, so two runs on the same bars produce byte-identical orders.

## Dev window results

Graded locally with the competition kit (`grade-local`, dev window of 1,440 one-minute bars):

| Bot | Net PnL (USDC) | Trades | Max drawdown |
| --- | ---: | ---: | ---: |
| This bot | +34.37 | 3 | 1.93% |
| momentum (house baseline) | +29.67 | 1 | 1.94% |
| buy-and-hold (house baseline) | +25.26 | 1 | 1.94% |
| hold-cash (house baseline) | 0.00 | 0 | 0.00% |
| rsi-bollinger (kit baseline) | −14.90 | 13 | 2.30% |
| adx-momentum (kit baseline) | −40.00 | 28 | 5.25% |
| ema-cross (house baseline) | −107.37 | 72 | 11.43% |

The bot's action log was byte-identical across repeated grades.

## Layout

- `main.py` — the bot (Python 3.13, standard library only), run by the grader as `python3 -P -s /bot/main.py`.
- `vendor/makefun_bars.py` — the competition kit's Python protocol shim, vendored byte-for-byte; it owns the wire protocol, account state and order checks.
- `LICENSE` — MIT.

## Reproduce the dev grade

With the competition kit unpacked next to this repository:

```bash
node <kit>/cli/makefun.mjs grade-local --kit <kit> --bot . --driver process --worktree
```

(Use `--driver docker` for the pinned sandbox image, or have `python3.13` on PATH for the process driver.)
