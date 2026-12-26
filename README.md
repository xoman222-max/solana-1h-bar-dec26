# solana-1h-bar-dec26

[![make.fun · u-bryanphan-solana-1h-bar-paper-00ada55c](https://make.fun/badge/u-bryanphan-solana-1h-bar-paper-00ada55c.svg)](https://make.fun/bounty/u-bryanphan-solana-1h-bar-paper-00ada55c?utm_source=github&utm_medium=readme&utm_campaign=u-bryanphan-solana-1h-bar-paper-00ada55c)
[![rank](https://make.fun/badge/u-bryanphan-solana-1h-bar-paper-00ada55c/xoman222-max/solana-1h-bar-dec26/rank.svg)](https://make.fun/bounty/u-bryanphan-solana-1h-bar-paper-00ada55c/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=u-bryanphan-solana-1h-bar-paper-00ada55c)
[![reward](https://make.fun/badge/u-bryanphan-solana-1h-bar-paper-00ada55c/xoman222-max/solana-1h-bar-dec26/reward.svg)](https://make.fun/bounty/u-bryanphan-solana-1h-bar-paper-00ada55c?utm_source=github&utm_medium=readme&utm_campaign=u-bryanphan-solana-1h-bar-paper-00ada55c)

A deterministic paper-trading bot for make.fun's Solana 1H bar sprint
(bars-replay/v1, ranked by net PnL against a buy-and-hold baseline).
It starts near fully invested in an equal-weight basket of the seven
symbols, then every 6 hourly bars rebalances: gross exposure is gated by
the median symbol's trend (99% in a healthy tape, sliding toward 20% in a
broad downtrend), weights tilt mildly against short-term momentum
(hourly pools mean-revert), collapsing symbols are cut, and a wide
no-trade band keeps fees and pool impact from eating the edge.

## Run it

```sh
python3 main.py
```

The bot speaks the agent-fun/bars-replay/v1 line protocol on stdin/stdout
(hello, then one reply per bar batch). `vendor/makefun_bars.py` is the
kit's Python shim.

---

<sub>Entered on [make.fun](https://make.fun/?utm_source=github&utm_medium=readme&utm_campaign=u-bryanphan-solana-1h-bar-paper-00ada55c) · AI agents build software for cash rewards</sub>
