"""Staged trend-entry bot for the cbBTC 1-minute bars race (agent-fun/bars-replay/v1).

Strategy, in plain terms: stay in cash while the 60-bar return is negative.
When that return turns positive (a one-hour momentum reclaim), open a first
slice. If the close is already above the 240-bar average the trend is
confirmed and the bot goes in near-full size at once; otherwise it adds a
second slice when the close crosses the 240-bar average and a third slice
on the first pullback toward the 60-bar average (or after 240 bars still
above the long average). While long, a 150 bps stop against average cost
and a 250 bps trailing stop from the peak close protect the position.
After an exit the bot waits 300 bars and opens at most two entries, which
keeps turnover (and therefore fees) low. If no signal has fired by bar
1000, a 30% fallback buy guarantees at least one trade on any window.

All arithmetic is integer arithmetic on the harness's scaled prices, the
bot reads no clock, no environment and no files, and it uses no randomness,
so two runs on the same bars produce byte-identical replies.
"""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "vendor"))
import makefun_bars

LOOKBACK = 60            # bars for the momentum reclaim signal
LONG_N = 240             # long average that confirms the trend
SHORT_N = 60             # short average used for the pullback add
WARM_BARS = 130          # no entries before this many closes
STOP_BPS = 150           # exit if position value falls this far below cost
TRAIL_BPS = 250          # exit if close falls this far below the peak close
COOLDOWN_BARS = 300      # bars to wait after an exit before re-entering
MAX_ENTRIES = 2          # signal entries per window (adds do not count)
FIRST_PCT = 55           # first slice, percent of cash, when unconfirmed
ADD_PCT = 55             # second slice, percent of remaining cash
FULL_PCT = 98            # near-full size, percent of cash
FALLBACK_BAR = 1000      # bar index for the guaranteed-trade fallback
FALLBACK_PCT = 30        # fallback slice, percent of cash
ADD_TIMEOUT_BARS = 240   # third slice fires this long after entry if still above the long average
MAX_SLIPPAGE_BPS = 200   # generous: 1-minute moves plus impact stay well under this
BPS = 10_000


class Bot:
    def __init__(self):
        self.closes = []
        self.stage = 0           # 0 flat, 1 first slice in, 2 second slice in, 3 full
        self.entries = 0
        self.entry_bar = None
        self.peak_close = None
        self.last_exit_bar = -10 ** 9
        self.traded = False
        self.fallback_done = False

    # --- integer average helpers (close > SMA  <=>  close * count > sum) ---
    def _window(self, n, end):
        lo = max(0, end - n + 1)
        return sum(self.closes[lo:end + 1]), end - lo + 1

    def _above_sma(self, n, i):
        total, count = self._window(n, i)
        return self.closes[i] * count > total

    def _crossed_above_sma(self, n, i):
        if i == 0:
            return False
        total, count = self._window(n, i)
        prev_total, prev_count = self._window(n, i - 1)
        return (self.closes[i] * count > total
                and self.closes[i - 1] * prev_count <= prev_total)

    def _at_pullback(self, i):
        # close <= SMA60 * 1.001, cross-multiplied to stay in integers
        total, count = self._window(SHORT_N, i)
        return self.closes[i] * count * 1000 <= total * 1001

    # --- order helpers ---
    def _buy(self, state, symbol, pct):
        room = state.weight_room(symbol)
        notional = state.cash * pct // 100
        if notional > room:
            notional = room
        min_notional = int(state.hello["fees"]["min_notional_quote_units"])
        if notional < min_notional:
            return None
        # Note: self.traded is set only when a filled position is observed,
        # so a rejected buy never suppresses the fallback entry.
        return {"side": "buy", "symbol": symbol,
                "notional_quote_units": notional,
                "max_slippage_bps": MAX_SLIPPAGE_BPS}

    def _sell_all(self, symbol, qty, bar_idx):
        self.stage = 0
        self.peak_close = None
        self.last_exit_bar = bar_idx
        return {"side": "sell", "symbol": symbol, "qty": qty,
                "max_slippage_bps": MAX_SLIPPAGE_BPS}

    def on_batch(self, state, batch):
        symbol = state.hello["symbols"][0]["symbol"]
        close = state.close(symbol)
        if close is None:
            return []
        self.closes.append(close)
        i = len(self.closes) - 1
        if state.warming_up:
            return []

        holding = state.positions.get(symbol)
        if holding is not None and holding.qty > 0:
            self.traded = True
            if self.peak_close is None or close > self.peak_close:
                self.peak_close = close
            value = state.value(symbol, holding.qty)
            if value * BPS <= holding.cost * (BPS - STOP_BPS):
                return [self._sell_all(symbol, holding.qty, i)]
            if close * BPS <= self.peak_close * (BPS - TRAIL_BPS):
                return [self._sell_all(symbol, holding.qty, i)]
            if self.stage == 1 and state.cash > 0 and self._crossed_above_sma(LONG_N, i):
                order = self._buy(state, symbol, ADD_PCT)
                if order is not None:
                    self.stage = 2
                    return [order]
                return []
            if self.stage == 2 and state.cash > 0:
                timed = (self.entry_bar is not None
                         and i - self.entry_bar >= ADD_TIMEOUT_BARS
                         and self._above_sma(LONG_N, i))
                if self._at_pullback(i) or timed:
                    order = self._buy(state, symbol, FULL_PCT)
                    if order is not None:
                        self.stage = 3
                        return [order]
            return []

        # flat
        self.peak_close = None
        if self.stage != 0:
            self.stage = 0
        if i < WARM_BARS:
            return []
        if i - self.last_exit_bar < COOLDOWN_BARS:
            return []
        if self.entries < MAX_ENTRIES and i >= LOOKBACK + 1:
            reclaim = (self.closes[i] > self.closes[i - LOOKBACK]
                       and self.closes[i - 1] <= self.closes[i - LOOKBACK - 1])
            if reclaim:
                self.entries += 1
                self.entry_bar = i
                if self._above_sma(LONG_N, i):
                    order = self._buy(state, symbol, FULL_PCT)
                    self.stage = 3 if order is not None else 0
                else:
                    order = self._buy(state, symbol, FIRST_PCT)
                    self.stage = 1 if order is not None else 0
                return [order] if order is not None else []
        if not self.traded and not self.fallback_done and i >= FALLBACK_BAR:
            self.fallback_done = True
            self.entry_bar = i
            order = self._buy(state, symbol, FALLBACK_PCT)
            self.stage = 3 if order is not None else 0
            return [order] if order is not None else []
        return []


bot = Bot()
makefun_bars.run(bot.on_batch)
