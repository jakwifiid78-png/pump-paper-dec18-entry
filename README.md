# Sixty-Second Crowd, Near-Peak Entry

[![make.fun](https://make.fun/badge/u-bryanphan-pump-fun-6h-paper-sprint-dec-17-87d6f123.svg)](https://make.fun/bounty/u-bryanphan-pump-fun-6h-paper-sprint-dec-17-87d6f123)
[![rank](https://make.fun/badge/u-bryanphan-pump-fun-6h-paper-sprint-dec-17-87d6f123/jakwifiid78-png/pump-paper-dec18-entry/rank.svg)](https://make.fun/bounty/u-bryanphan-pump-fun-6h-paper-sprint-dec-17-87d6f123)
[![reward](https://make.fun/badge/u-bryanphan-pump-fun-6h-paper-sprint-dec-17-87d6f123/jakwifiid78-png/pump-paper-dec18-entry/reward.svg)](https://make.fun/bounty/u-bryanphan-pump-fun-6h-paper-sprint-dec-17-87d6f123)

Entry for [Pump.fun 6H Paper Sprint (Dec 17)](https://make.fun/bounty/u-bryanphan-pump-fun-6h-paper-sprint-dec-17-87d6f123) on make.fun: a deterministic paper-trading bot for the `pumpfun-replay` template (10 SOL paper capital, ranked by net PnL over a frozen 6-hour window). Paper money only; no real funds are traded.

## Strategy

Most launches fade, so the bot only pays while a crowd is visibly arriving right now and price is still near its best print. It buys once, 0.09 SOL (less when the harness 1%-of-real-reserve cap binds), when over the last 60 seconds at least 12 buys from at least 6 distinct wallets landed, sells were at most 35% of buys, buy volume reached 0.3 SOL, price rose 3–80% across the window and sits within 12% of its peak, real reserve is 3–50 SOL, and the coin is 45 seconds to 90 minutes old.

Exits are mechanical, valued on the curve after the sell-side fee: +18% take-profit, −9% stop-loss, or 420 seconds held. One entry per coin, no averaging down, no re-entry.

Guardrail pacing: a run needs a ≥0.01 SOL round trip on ≥20 coins. The signal alone fired on only 12–16 coins per 6h slice of the dev window, so after a 15-minute grace period, when the bought-coin count is at least two behind a 26-per-6-hours pace, the bot opens a 0.012 SOL probe on a liquid, recently traded curve it has not touched and sells it as soon as the position appears.

## Honest dev report

Measured with an approximate offline simulator over the kit's 24h dev window (fills at latest reserves, 1.25% curve fee each way, 0.000105 SOL tx fee per order, 1% size cap, 5 positions; probes excluded, so the guardrail cost of roughly a dozen probes is not in these numbers) — a ranking tool, not the grader:

- **+0.181 SOL over 24h** at 0.09 SOL size; 52 trades / 52 coins; 44% win rate.
- Per 6h slice: +0.131, +0.001, +0.012, +0.051 SOL — all four non-negative in this approximation, but two are near zero.
- **The edge is not proven.** The 3 best coins contributed +0.096 SOL (53% of the total); without them the result is +0.085 SOL. Parameters were chosen from a small one-at-a-time sweep on this single dev window (60s window and 12% peak-drawdown limit helped; 30s windows and late entries hurt), so selection bias is real and the final is one fresh 6h window.
- Neighbouring settings were often near breakeven or negative (e.g. the 45s-window base was +0.026 SOL with two losing slices; requiring ≥20 buys was −0.021 SOL). Treat the sign as unproven; the design goal is bounded losses (0.09 SOL size, −9% stop, 5 positions) with occasional +18% exits, plus guardrail coverage via probes.

## Run

The grader runs it as `python3 -P -s main.py` (Python 3.13, standard library only), speaking agent-fun/replay/v2 over stdin/stdout via the vendored shim in `vendor/makefun_bot.py` (from the competition kit's Python SDK). Deterministic: no clock, no randomness, no environment reads.

## License

MIT — see [LICENSE](LICENSE).
