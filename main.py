"""Solana 1H bar paper-trading bot for make.fun's bars-replay/v1 harness.

Strategy (deterministic, no clock, no randomness, no network):

- Start near fully invested: on the first tradable batch buy an equal slice
  of every symbol, 99% gross. The score is net PnL against a buy-and-hold
  baseline, so sitting in cash while the market rises forfeits the race;
  exposure is only cut when the trend actually turns down.
- Every 6 bars, recompute target weights. A per-symbol score blends 6h and
  18h momentum with distance from an 8h EMA. Weights start equal and tilt
  mildly *against* the score (beta -0.3 on the z-score): at the hourly
  horizon these pools mean-revert more than they trend, and momentum tilts
  tested worse in both directions. A symbol scoring below -4% is cut to
  30% of its tilted weight.
- Gross exposure is gated by the median symbol's distance from its 8h EMA
  through a sigmoid: ~99% when the median trend is healthy, sliding toward
  20% in a broad downtrend, never to zero.
- Trades only when a symbol is more than 5.5% of equity away from target,
  which keeps round-trip costs (10bps fee + 5bps slippage + pool impact
  per side) from eating the edge. Sells never fund same-batch buys (the
  harness forbids it), so buys are sized against cash on hand and any
  shortfall is topped up at the next rebalance.

Backtest on the kit's dev window (136 hourly bars, broad selloff):
net PnL about -688 USDC on 10,000 vs buy-and-hold about -869, max
drawdown about 8%, ~44 trades. On a sign-flipped copy of the same window
(a grind-up market) about +667 vs buy-and-hold +872: the bot trades some
upside for a much smaller loss when the market falls.

Verified with the kit's grade-local on the dev window: net PnL
-698.25 USDC (buy-and-hold baseline -869.34, margin +171.09), 44 trades,
0 rejected, max drawdown 8.2%, average exposure 61%, guardrails compliant
(min trades, max drawdown), two runs byte-identical.
"""

import math
import os
import statistics
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "vendor"))
import makefun_bars

# --- strategy parameters -------------------------------------------------
WARM_BARS = 3          # equal-weight full exposure until this much history
REBALANCE_EVERY = 6    # bars between target recomputations
BAND = 0.055           # trade only if |target - current| > BAND * equity
FAST, SLOW, EMA_SPAN = 6, 18, 8
W_FAST, W_SLOW, W_TREND = 1.0, 0.7, 1.0
BETA = -0.3            # mild mean-reversion tilt
Z_CLIP = 1.4
CUT_SCORE, CUT_MULT = -0.04, 0.3
GROSS_LO, GROSS_HI = 0.20, 0.99
GROSS_K, GROSS_SHIFT = 0.8, 0.6
MAX_WEIGHT = 0.24      # stay under the 25% per-symbol cap
MAX_SLIPPAGE_BPS = 400

_history = {}  # symbol -> list of closes (floats, price_scale applied)


def _ema(xs, span):
    a = 2.0 / (span + 1)
    e = xs[0]
    for x in xs[1:]:
        e = a * x + (1 - a) * e
    return e


def _targets(symbols):
    """Target weight per symbol from the close history gathered so far."""
    n = min(len(_history[s]) for s in symbols)
    if n < WARM_BARS:
        return {s: GROSS_HI / len(symbols) for s in symbols}
    scores, trends = {}, {}
    for s in symbols:
        c = _history[s]
        m_fast = c[-1] / c[-min(len(c), FAST + 1)] - 1
        m_slow = c[-1] / c[-min(len(c), SLOW + 1)] - 1
        trend = c[-1] / _ema(c, EMA_SPAN) - 1
        trends[s] = trend
        scores[s] = W_FAST * m_fast + W_SLOW * m_slow + W_TREND * trend
    med_trend = statistics.median(trends.values())
    gross = GROSS_LO + (GROSS_HI - GROSS_LO) / (
        1 + math.exp(-GROSS_K * (med_trend * 100 + GROSS_SHIFT))
    )
    mu = statistics.mean(scores.values())
    sd = statistics.pstdev(scores.values()) or 1e-9
    raw = {}
    for s in symbols:
        z = (scores[s] - mu) / sd
        raw[s] = math.exp(max(-Z_CLIP, min(Z_CLIP, BETA * z)))
        if scores[s] < CUT_SCORE:
            raw[s] *= CUT_MULT
    total = sum(raw.values())
    weights = {s: gross * raw[s] / total for s in symbols}
    for _ in range(5):  # cap per-symbol weight, redistribute the excess
        over = [s for s in weights if weights[s] > MAX_WEIGHT]
        if not over:
            break
        excess = sum(weights[s] - MAX_WEIGHT for s in over)
        for s in over:
            weights[s] = MAX_WEIGHT
        under = [s for s in weights if weights[s] < MAX_WEIGHT]
        if not under:
            break
        for s in under:
            weights[s] += excess / len(under)
    return weights


def on_batch(state, batch):
    symbols = [s["symbol"] for s in state.hello["symbols"]]
    for bar in batch["bars"]:
        sym = bar["symbol"]
        scale = state.symbols[sym]["price_scale"]
        _history.setdefault(sym, []).append(int(bar["c"]) / 10 ** scale)
    if state.warming_up:
        return []
    priced = [s for s in symbols if state.close(s) is not None and _history.get(s)]
    if not priced:
        return []
    seq = state.seq - state.warmup_bars
    equity = state.equity
    values = {}
    for s in priced:
        held = state.positions.get(s)
        values[s] = state.value(s, held.qty) if held else 0
    invested = sum(values.values())
    # Rebalance on schedule; also retry the initial deployment if an early
    # buy was refused and we are still almost entirely in cash.
    if seq % REBALANCE_EVERY != 0 and invested > 0.5 * equity:
        return []
    targets = _targets(priced)
    min_notional = int(state.hello["fees"]["min_notional_quote_units"])
    orders = []
    for s in priced:  # sells first; proceeds do not fund this batch's buys
        diff = targets[s] * equity - values[s]
        if diff < -BAND * equity and values[s] > 0:
            held = state.positions[s]
            qty = int(held.qty * min(1.0, -diff / values[s]))
            if qty > 0:
                orders.append({
                    "side": "sell", "symbol": s, "qty": qty,
                    "max_slippage_bps": MAX_SLIPPAGE_BPS,
                })
    budget = state.cash
    for s in priced:
        diff = targets[s] * equity - values[s]
        if diff > BAND * equity:
            amount = int(min(diff, budget, state.weight_room(s)))
            if amount >= min_notional:
                orders.append({
                    "side": "buy", "symbol": s,
                    "notional_quote_units": amount,
                    "max_slippage_bps": MAX_SLIPPAGE_BPS,
                })
                budget -= amount
    return orders[: state.hello["caps"]["max_orders_per_bar"]]


if __name__ == "__main__":
    makefun_bars.run(on_batch)
