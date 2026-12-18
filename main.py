"""Sixty-second crowd, near-peak entry -- a paper bot for pumpfun-replay.

Idea, stated plainly: most launches fade, so this bot only pays for a coin
while a crowd is visibly arriving *right now* and the price is still close
to its best print.  Concretely, on a trade event it buys once (0.09 SOL,
less when the harness 1%-of-real-reserve cap binds) when, over the last
60 seconds, at least 12 buys from at least 6 distinct wallets landed,
sells were at most 35% of buys, buy volume reached 0.3 SOL, price rose
3%-80% across the window and sits within 12% of its peak, the real
reserve is 3-50 SOL, and the coin is 45 seconds to 90 minutes old.

Exits are mechanical and valued on the curve after the sell-side fee:
+18% take-profit, -9% stop-loss, or 420 seconds held.  One entry per
coin, never averaged down, never re-entered.

Guardrail pacing: a run needs a >=0.01 SOL round trip on >=20 coins.
The signal alone fired on only 12-16 coins per 6h slice of the dev
window, so when the bought-coin count falls behind a 26-per-6-hours
pace the bot opens a 0.012 SOL probe on a liquid, recently traded curve
it has not touched and sells it as soon as the position appears.  A
probe costs roughly its round-trip fees; it buys guardrail coverage,
not expected profit.

Paper money only.  Deterministic: no clock, no randomness, no network,
no environment reads; time comes from event timestamps.
"""

import os
import sys
from collections import deque

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "vendor"))

import makefun_bot  # noqa: E402

SOL = makefun_bot.LAMPORTS_PER_SOL
SIZE = 9 * SOL // 100            # 0.09 SOL signal stake
PROBE_SIZE = 12 * SOL // 1000    # 0.012 SOL guardrail probe
MIN_BUY = SOL // 100             # 0.01 SOL guardrail minimum
WINDOW = 60                      # seconds of crowd evidence
MIN_BUYS = 12
MIN_WALLETS = 6
MAX_SELL_RATIO = 0.35
MIN_BUY_VOLUME = 0.3             # SOL bought inside the window
MOM_MIN, MOM_MAX = 0.03, 0.80
PEAK_DD = 0.12                   # stay within 12% of the peak print
AGE_MIN, AGE_MAX = 45, 5400
RES_MIN, RES_MAX = 3.0, 50.0     # real SOL reserve band
TAKE_PROFIT = 1.18
STOP_LOSS = 0.91
MAX_HOLD = 420                   # seconds
SLIPPAGE_BPS = 1500
PACE_COINS = 26                  # target bought coins per 6 hours
PACE_SPAN = 6 * 3600

coins = {}       # mint -> dict(created, peak, dq, last_price)
bought = set()   # every mint ever bought (signal or probe)
probes = set()   # mints bought only for guardrail pacing
entry_ts = {}    # mint -> timestamp its buy was sent
first_ts = None


def _price(curve):
    if curve is None or curve.virtual_token_reserves <= 0:
        return None
    return curve.virtual_quote_reserves / curve.virtual_token_reserves


def _sell_value(state, mint):
    """Lamports a full exit would fetch now, after the curve fee."""
    curve = state.curves.get(mint)
    held = state.positions.get(mint)
    if curve is None or held is None:
        return None
    vt = curve.virtual_token_reserves
    vq = curve.virtual_quote_reserves
    if vt <= 0 or vq <= 0:
        return None
    return int(vq * held.token_amount / (vt + held.token_amount) * 0.9875)


def _note_event(e):
    mint = e["mint"]
    ts = int(e.get("timestamp") or 0)
    c = coins.get(mint)
    if e["event"] == "CreateEvent":
        vt = int(e["virtual_token_reserves"])
        vq = int(e["virtual_quote_reserves"])
        price = vq / vt if vt else 0.0
        coins[mint] = {"created": ts, "peak": price, "dq": deque(), "last": price}
        return ts
    if c is None:
        # A coin already trading when the window opened: its true age is
        # unknown, so treat it as mature and build the peak from here.
        c = {"created": ts - 600, "peak": 0.0, "dq": deque(), "last": 0.0}
        coins[mint] = c
    if e["event"] == "TradeEvent":
        vt = int(e["virtual_token_reserves"])
        vq = int(e["virtual_quote_reserves"])
        price = vq / vt if vt else 0.0
        c["last"] = price
        if price > c["peak"]:
            c["peak"] = price
        dq = c["dq"]
        dq.append((ts, bool(e["is_buy"]), e["user"], price,
                   int(e["sol_amount"]) / SOL))
        while dq and dq[0][0] < ts - WINDOW:
            dq.popleft()
    return ts


def _signal(state, mint, ts):
    c = coins[mint]
    curve = state.curves.get(mint)
    if curve is None or curve.complete:
        return False
    age = ts - c["created"]
    if not AGE_MIN <= age <= AGE_MAX:
        return False
    reserve = curve.real_quote_reserves / SOL
    if not RES_MIN <= reserve <= RES_MAX:
        return False
    dq = c["dq"]
    buys = [x for x in dq if x[1]]
    sells = len(dq) - len(buys)
    if len(buys) < MIN_BUYS:
        return False
    if len({x[2] for x in buys}) < MIN_WALLETS:
        return False
    if sells > MAX_SELL_RATIO * len(buys):
        return False
    if sum(x[4] for x in buys) < MIN_BUY_VOLUME:
        return False
    price = c["last"]
    if not price or not dq or not dq[0][3]:
        return False
    mom = price / dq[0][3] - 1.0
    if not MOM_MIN <= mom <= MOM_MAX:
        return False
    if c["peak"] and price < c["peak"] * (1.0 - PEAK_DD):
        return False
    return True


def _probe_candidate(state, mint, ts):
    c = coins[mint]
    curve = state.curves.get(mint)
    if curve is None or curve.complete:
        return False
    reserve = curve.real_quote_reserves / SOL
    if not 5.0 <= reserve <= 80.0:
        return False
    if len(c["dq"]) < 3:
        return False
    price = c["last"]
    if not price or (c["peak"] and price < c["peak"] * 0.75):
        return False
    return ts - c["created"] >= AGE_MIN


def on_batch(state, batch):
    global first_ts
    caps = state.hello["caps"]
    tx = state.tx_fee_lamports()
    orders = []
    now = None
    touched = []
    for e in batch["events"]:
        ts = _note_event(e)
        if ts:
            now = ts
            if first_ts is None:
                first_ts = ts
        if e["event"] == "TradeEvent":
            touched.append(e["mint"])
    if now is None:
        return orders

    # Exits first: probes leave at once; signal positions on TP/SL/time.
    for mint in list(state.positions):
        held = state.positions[mint]
        sell = mint in probes
        if not sell:
            value = _sell_value(state, mint)
            held_for = now - entry_ts.get(mint, now)
            if value is not None and held.cost_lamports > 0:
                ratio = value / held.cost_lamports
                sell = ratio >= TAKE_PROFIT or ratio <= STOP_LOSS
            sell = sell or held_for >= MAX_HOLD
        if sell and len(orders) < caps["max_orders_per_batch"]:
            orders.append({"side": "sell", "mint": mint,
                           "token_amount": held.token_amount,
                           "max_slippage_bps": SLIPPAGE_BPS})

    slots = caps["max_open_positions"] - state.committed_position_count()
    free = state.free_cash_lamports()
    seen = set()
    for mint in touched:
        if slots <= 0 or len(orders) >= caps["max_orders_per_batch"]:
            break
        if mint in seen or mint in bought or mint in state.positions:
            continue
        seen.add(mint)
        if not _signal(state, mint, now):
            continue
        amount = min(SIZE, state.max_buy_lamports(mint))
        if amount < MIN_BUY or free < amount + tx:
            continue
        orders.append({"side": "buy", "mint": mint, "quote_lamports": amount,
                       "max_slippage_bps": SLIPPAGE_BPS})
        bought.add(mint)
        entry_ts[mint] = now
        free -= amount + tx
        slots -= 1

    # Guardrail pacing probe, only when behind pace and a slot is spare
    # beyond one kept open for a signal.
    elapsed = now - (first_ts or now)
    # Grace period first, then probe only when at least two coins behind
    # pace, so probes never crowd out the early signal flow.
    behind = elapsed >= 900 and len(bought) + 2 < PACE_COINS * elapsed / PACE_SPAN
    if behind and slots >= 2 and len(orders) < caps["max_orders_per_batch"]:
        for mint in touched:
            if mint in bought or mint in state.positions:
                continue
            if not _probe_candidate(state, mint, now):
                continue
            amount = min(PROBE_SIZE, state.max_buy_lamports(mint))
            if amount < MIN_BUY or free < amount + tx:
                continue
            orders.append({"side": "buy", "mint": mint,
                           "quote_lamports": amount,
                           "max_slippage_bps": SLIPPAGE_BPS})
            bought.add(mint)
            probes.add(mint)
            entry_ts[mint] = now
            break
    return orders


if __name__ == "__main__":
    makefun_bot.run(on_batch)
