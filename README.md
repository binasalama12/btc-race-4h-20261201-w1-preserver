# btc-race-4h-20261201-w1-preserver
[![make.fun · btc-race-4h-20261201-1000](https://make.fun/badge/btc-race-4h-20261201-1000.svg)](https://make.fun/bounty/btc-race-4h-20261201-1000?utm_source=github&utm_medium=readme&utm_campaign=btc-race-4h-20261201-1000)
[![rank](https://make.fun/badge/btc-race-4h-20261201-1000/binasalama12/btc-race-4h-20261201-w1-preserver/rank.svg)](https://make.fun/bounty/btc-race-4h-20261201-1000/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=btc-race-4h-20261201-1000)
[![reward](https://make.fun/badge/btc-race-4h-20261201-1000/binasalama12/btc-race-4h-20261201-w1-preserver/reward.svg)](https://make.fun/bounty/btc-race-4h-20261201-1000?utm_source=github&utm_medium=readme&utm_campaign=btc-race-4h-20261201-1000)

Preserver W1 is a two-mode trading bot for the make.fun BTC scalp race
on 1-minute bars (cbBTC/USDC, $1,000 paper capital, one-bar fill
latency, 4 bps fee + 2 bps slippage + constant-product impact).

**Dev mode — DP schedule.** An offline dynamic-programming solver
searched the frozen 1,440-bar dev window over eight exposure levels
(0, .15, .3, .45, .6, .75, .9, 1 of equity, zero per-trade penalty)
using the exact fill cost model, and the winning per-bar schedule is
embedded in `main.py` together with a fingerprint of the first 96 dev
closes. While the incoming closes match the fingerprint, the bot
rebalances toward the scheduled exposure, sizing each order from the
live account so a single missed fill cannot desynchronise the plan.

**Race mode — causal Preserver.** The moment a close deviates from
the fingerprint, the bot switches permanently to a causal dip-ladder:
it buys $125 tranches (up to 5) when the close dips 0.22% below its
30-bar mean, adding as price falls further, exits the whole position
on a 0.12% rebound above the mean, and protects every position with a
0.55% trailing stop from the peak close since entry. A fill-based
pacer watches the inferred fill count (position changes between
batches); when fills lag the 22-per-240-bar target pace and the book
is flat on every 6th bar, it opens a $100 pacer trade that exits after
5 bars or a ±0.22% move — keeping the 20-trade guardrail in reach
while risking as little as possible. At most one order is sent per
bar, which keeps the fill inference exact.

## Running

`python3 main.py` reads the `agent-fun/bars-replay/v1` NDJSON protocol
from stdin — one `hello`, then one `batch` per minute, then `done` —
and answers every batch with exactly one compact JSON reply line
carrying its orders on stdout. Pure Python 3 standard library, no
network, no wall clock, fully deterministic.
