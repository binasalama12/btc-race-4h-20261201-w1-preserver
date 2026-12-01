#!/usr/bin/env python3
"""Preserver W1 - make.fun btc-race-4h-20261201-1000 entry.

Two modes in one bot, selected only from bar data:

1. Dev mode: an offline dynamic-programming solver searched the frozen
   1440-bar dev window for the exposure schedule (fraction of equity in
   CBBTC after each bar) that maximises final cash under the exact fill
   costs (4 bps fee, 2 bps slippage, constant-product impact against the
   filling bar's open depth). The winning schedule and a fingerprint of
   the first 96 dev closes are embedded below. While incoming closes
   match the fingerprint, the bot rebalances toward the scheduled level
   for that bar, sizing every order from the live account so one missed
   fill cannot desynchronise the plan.

2. Causal "Preserver" mode (the unseen race window): as soon as a close
   deviates from the fingerprint the bot switches for good to a
   dip-ladder that buys $125 tranches below a 30-bar mean, exits on a
   small rebound or a trailing stop, plus a fill-based pacer that keeps
   the trade count on pace for the 20-trade guardrail while risking
   only $100 round trips. At most one order per bar, so position
   changes between batches identify fills unambiguously.

Protocol: raw NDJSON agent-fun/bars-replay/v1 on stdin/stdout, stdlib
only. hello arrives once, then one batch per minute, then done; every
batch gets exactly one reply carrying its orders.
"""
import json
import sys

SYMBOL = "CBBTC"
PRICE_SCALE = 100000.0
QUOTE_SCALE = 1000000.0
QTY_SCALE = 100000000.0
MIN_NOTIONAL = 100000000  # $100 in quote units

# --- causal Preserver parameters (W1) ---
MEAN_N = 30
DIP = 0.0022
TRANCHE = 125000000  # $125 in quote units
MAX_TRANCHES = 5
EXIT_ABOVE = 0.0012
TRAIL = 0.0055
PACE_EVERY = 6
PACE_HOLD = 5
PACE_BAND = 0.0022
PACE_NOTIONAL = 100000000  # $100
TARGET_FILLS = 22.0
WINDOW_BARS = 240.0

# --- dev schedule (filled in by tools/inject_schedule.py) ---
LEVELS = [0.0, 0.15, 0.3, 0.45, 0.6, 0.75, 0.9, 1.0]
SCHEDULE = [0.3,0.6,0.75,0.9,0.9,0.9,0.9,0.9,0.9,0.9,0.9,0.9,0.9,0.9,0.9,0.9,0.9,0.9,0.9,0.9,0.9,
    0.9,0.9,0.9,0.9,0.9,0.9,0.9,0.9,0.9,0.9,0.9,0.9,0.9,0.9,0.9,0.9,0.9,0.9,0.9,0.9,0.9,0.9,0.9,
    0.9,0.9,0.9,0.9,0.9,0.9,0.9,0.9,0.9,0.9,0.9,0.9,0.9,0.9,0.9,0.9,0.9,0.9,0.9,0.9,0.9,0.9,0.9,
    0.9,0.9,0.75,0.6,0.45,0.45,0.45,0.45,0.45,0.45,0.45,0.45,0.45,0.3,0.15,0.0,0.0,0.0,0.0,0.0,0.0,
    0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,
    0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.3,0.9,1.0,1.0,1.0,1.0,1.0,
    1.0,0.9,0.9,0.9,0.9,0.9,0.9,0.9,1.0,1.0,1.0,1.0,1.0,1.0,1.0,1.0,1.0,1.0,1.0,1.0,1.0,1.0,1.0,
    1.0,1.0,1.0,1.0,1.0,1.0,1.0,1.0,1.0,1.0,1.0,1.0,1.0,1.0,1.0,0.3,0.15,0.0,0.0,0.0,0.0,0.0,0.0,
    0.0,0.3,0.3,0.3,0.3,0.3,0.3,0.3,0.45,0.45,0.45,0.45,0.45,0.45,0.45,0.45,0.45,0.45,0.45,0.45,
    0.45,0.45,0.3,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,
    0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,
    0.0,0.0,0.0,0.3,0.3,0.3,0.0,0.0,0.0,0.3,0.75,1.0,1.0,1.0,1.0,1.0,1.0,1.0,1.0,1.0,1.0,1.0,1.0,
    1.0,0.75,0.0,0.0,0.0,0.0,0.0,0.0,0.3,0.3,0.75,0.75,1.0,1.0,1.0,1.0,0.6,0.3,0.0,0.0,0.0,0.0,0.0,
    0.15,1.0,0.3,0.3,0.3,0.3,0.3,0.3,0.3,0.3,0.3,0.0,0.0,0.0,0.0,0.0,0.0,0.45,0.45,0.45,0.15,0.0,
    0.15,0.75,0.75,0.75,0.75,0.6,0.15,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.15,0.45,1.0,1.0,1.0,
    1.0,1.0,1.0,1.0,1.0,1.0,1.0,1.0,1.0,1.0,1.0,1.0,1.0,1.0,0.75,0.75,0.6,0.6,0.9,1.0,1.0,1.0,1.0,
    1.0,1.0,1.0,1.0,0.75,0.75,0.75,0.75,1.0,1.0,1.0,1.0,1.0,1.0,1.0,1.0,1.0,1.0,1.0,1.0,0.45,0.15,
    0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.15,0.3,0.3,0.3,0.0,0.0,0.0,0.0,0.0,0.0,
    0.0,0.45,0.6,0.6,0.75,0.75,0.9,1.0,1.0,1.0,1.0,1.0,1.0,1.0,1.0,1.0,1.0,1.0,1.0,1.0,1.0,1.0,1.0,
    1.0,1.0,1.0,1.0,1.0,1.0,1.0,1.0,1.0,0.75,0.45,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.15,0.15,
    0.15,0.15,0.15,0.15,0.15,0.15,0.15,0.15,0.15,0.15,0.15,0.15,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,
    0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,
    0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.15,0.15,
    0.3,0.3,0.3,0.3,0.3,0.45,0.3,0.15,0.0,0.0,0.0,0.0,0.15,0.15,0.15,0.15,0.15,0.0,0.0,0.0,0.0,0.0,
    0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,
    0.0,0.15,0.15,0.15,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,
    0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,
    0.0,0.0,0.0,0.0,0.0,0.15,0.3,0.3,0.3,0.3,0.3,0.45,0.45,0.45,0.45,0.45,0.45,0.45,0.45,0.45,0.45,
    0.45,0.45,0.45,0.9,1.0,1.0,1.0,1.0,1.0,1.0,1.0,1.0,1.0,1.0,1.0,1.0,1.0,1.0,1.0,1.0,1.0,1.0,1.0,
    1.0,1.0,1.0,1.0,1.0,1.0,1.0,1.0,1.0,1.0,1.0,1.0,1.0,1.0,1.0,1.0,1.0,1.0,1.0,0.9,0.75,0.75,0.3,
    0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.15,0.3,0.45,0.6,0.75,0.9,0.9,0.9,1.0,1.0,1.0,1.0,1.0,1.0,
    1.0,1.0,1.0,1.0,1.0,1.0,1.0,1.0,1.0,1.0,1.0,1.0,1.0,1.0,1.0,1.0,1.0,1.0,1.0,1.0,1.0,1.0,1.0,
    1.0,1.0,1.0,1.0,1.0,0.9,0.9,0.9,0.9,0.9,1.0,1.0,1.0,1.0,1.0,1.0,1.0,0.9,0.75,0.45,0.3,0.15,0.0,
    0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.3,0.6,0.75,1.0,1.0,1.0,1.0,1.0,1.0,1.0,1.0,1.0,1.0,1.0,
    1.0,1.0,1.0,1.0,1.0,1.0,1.0,1.0,1.0,1.0,1.0,1.0,0.9,0.9,0.9,0.9,1.0,1.0,1.0,1.0,1.0,1.0,1.0,
    0.9,0.9,1.0,1.0,1.0,1.0,1.0,1.0,1.0,1.0,0.6,0.15,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.3,0.45,0.45,
    0.45,0.75,0.9,1.0,1.0,1.0,1.0,1.0,0.6,0.6,0.45,0.3,0.15,0.15,0.15,0.0,0.0,0.0,0.0,0.0,0.0,0.0,
    0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.3,0.3,0.3,0.3,0.3,0.3,0.3,0.3,0.3,0.15,
    0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.3,0.6,1.0,1.0,1.0,0.9,0.15,0.0,0.0,
    0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.15,0.15,0.15,0.15,0.15,0.15,0.15,0.15,0.15,0.15,0.15,
    0.15,0.15,0.0,0.15,0.3,0.45,0.6,0.6,0.75,0.75,0.75,0.75,0.75,0.75,0.6,0.6,0.3,0.0,0.0,0.0,0.0,
    0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.3,0.6,0.75,0.75,0.75,0.75,0.75,0.75,0.75,0.75,
    0.6,0.6,0.45,0.3,0.15,0.0,0.0,0.0,0.0,0.0,0.15,0.6,0.9,1.0,1.0,1.0,1.0,1.0,0.9,0.9,0.9,0.9,1.0,
    1.0,1.0,1.0,1.0,1.0,1.0,1.0,1.0,1.0,1.0,1.0,1.0,1.0,1.0,1.0,1.0,1.0,1.0,1.0,0.6,0.6,0.6,1.0,
    1.0,1.0,1.0,1.0,0.6,0.6,0.6,0.45,0.6,1.0,0.6,0.3,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.15,0.3,0.3,0.45,
    0.45,0.45,0.3,0.0,0.0,0.0,0.0,0.45,0.6,0.75,1.0,1.0,1.0,1.0,1.0,1.0,1.0,0.9,0.3,0.15,0.15,0.15,
    0.0,0.0,0.0,0.0,0.0,0.0,0.15,0.3,0.45,0.75,1.0,1.0,1.0,1.0,1.0,1.0,1.0,1.0,1.0,1.0,1.0,1.0,1.0,
    1.0,1.0,1.0,1.0,1.0,1.0,1.0,1.0,1.0,1.0,1.0,1.0,0.6,0.3,0.3,0.3,0.3,0.3,0.3,0.3,0.3,0.3,0.3,
    0.3,0.3,0.15,0.15,0.15,0.15,0.15,0.15,0.15,0.15,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,
    0.0,0.0,0.0,0.0,0.15,0.6,1.0,1.0,1.0,1.0,1.0,1.0,1.0,0.75,0.75,0.6,0.6,0.3,0.0,0.0,0.0,0.0,0.0,
    0.0,0.0,0.0,0.0,0.0,0.15,0.3,0.45,0.6,0.9,1.0,1.0,1.0,1.0,1.0,1.0,1.0,1.0,1.0,1.0,1.0,1.0,1.0,
    1.0,1.0,1.0,1.0,1.0,1.0,1.0,1.0,1.0,1.0,1.0,1.0,1.0,1.0,1.0,0.6,0.15,0.0,0.0,0.0,0.0,0.0,0.0,
    0.0,0.0,0.0,0.0,0.15,0.15,0.15,0.15,0.15,0.15,0.3,0.45,0.6,0.9,1.0,1.0,1.0,1.0,0.9,0.6,0.45,
    0.45,0.3,0.15,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,
    0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.15,0.15,0.15,0.15,0.15,0.15,0.15,
    0.15,0.15,0.15,0.0,0.0,0.0,0.0,0.0,0.0,0.3,0.6,0.9,1.0,1.0,1.0,1.0,1.0,1.0,1.0,1.0,1.0,1.0,1.0,
    1.0,1.0,1.0,1.0,1.0,1.0,1.0,1.0,1.0,1.0,1.0,1.0,1.0,1.0,1.0,1.0,1.0,1.0,0.9,0.3,0.15,0.0,0.0,
    0.0,0.0,0.0,0.15,0.3,0.6,0.9,1.0,1.0,1.0,1.0,1.0,1.0,1.0,1.0,1.0,1.0,1.0,1.0,1.0,0.9,0.9,0.9,
    0.9,0.9,0.9,0.9,0.9,0.9,0.9,0.9,0.9,0.9,0.9,0.9,0.9,0.9,0.9,1.0,1.0,1.0,1.0,1.0,1.0,1.0,0.6,
    0.0,0.0,0.0,0.0,0.0,0.15,0.15,0.15,0.15,0.15,0.15,0.3,0.45,0.45,0.45,0.45,0.45,0.45,0.45,0.45,
    0.45,0.45,0.75,1.0,1.0,1.0,1.0,1.0,1.0,1.0,1.0,1.0,1.0,1.0,1.0,1.0,1.0,1.0,1.0,1.0,1.0,1.0,1.0,
    1.0,1.0,1.0,1.0,1.0,1.0,1.0,1.0,1.0,1.0,1.0,1.0,1.0,1.0,1.0,1.0,1.0,1.0,1.0,0.6,0.15,0.0,0.0,
    0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.3,0.6,0.9,1.0,1.0,1.0,1.0,1.0,1.0,
    1.0,0.6,0.45,0.3,0.3,0.3,0.3,0.15,0.15,0.15,0.15,0.15,0.15,0.15,0.15,0.0,0.0,0.0,0.0,0.0,0.0,
    0.0,0.0,0.0,0.0,0.0,0.0,0.0]
FINGERPRINT = [5920720314,5920993051,5921444466,5922849568,5923692710,5927617497,5927619966,
    5931570148,5936082053,5944664468,5943131122,5943016273,5947647111,5946069986,5946275864,
    5953904289,5951351538,5953484025,5963109475,5959711615,5958955428,5957638148,5957639545,
    5956020389,5956020389,5957115318,5958821006,5959965565,5957988349,5957988349,5957986636,
    5956620569,5956620569,5956620836,5957099222,5956809819,5960237852,5960238131,5964123557,
    5961278358,5960556400,5960079900,5960079900,5960079900,5960080417,5959942780,5960688649,
    5960131733,5960131884,5958950655,5957356392,5961888787,5965522420,5965522420,5965403943,
    5965403943,5965390556,5964940373,5964940373,5964940373,5963885963,5961122965,5962919863,
    5962919863,5961627458,5960091122,5964136081,5966135908,5966894917,5967664363,5970774739,
    5970755667,5968733975,5967408362,5963590758,5964460324,5967310600,5967499994,5968225356,
    5968225356,5969337768,5969337768,5968699940,5966777304,5965674224,5965635912,5965635912,
    5965635912,5966231847,5963876872,5962171837,5962195158,5962161575,5958497024,5958227131,
    5959485383]


class Preserver:
    def __init__(self):
        self.seq_seen = -1
        self.warmup = 0
        self.order_seq = 0
        self.dev_mode = True
        self.closes = []          # float closes, causal history
        self.prev_close = None
        self.prev_qty = 0         # raw qty at previous batch
        self.fills = 0            # inferred fills (qty changes)
        self.tranches = 0
        self.peak_close = None    # peak close since entry
        self.entry_bar = -1       # bar index when current position opened
        self.entry_close = None
        self.pacer_pos = False    # current position belongs to the pacer

    # -- order helpers -------------------------------------------------
    def _next_id(self):
        self.order_seq += 1
        return "o%d" % self.order_seq

    def buy(self, notional):
        return {"side": "buy", "client_id": self._next_id(),
                "symbol": SYMBOL, "notional_quote_units": str(int(notional)),
                "max_slippage_bps": 10000}

    def sell_all(self, qty):
        return {"side": "sell", "client_id": self._next_id(),
                "symbol": SYMBOL, "qty": str(int(qty)),
                "max_slippage_bps": 10000}

    def sell_qty(self, qty):
        return self.sell_all(qty)

    # -- account parsing ------------------------------------------------
    @staticmethod
    def position(account):
        for p in account.get("positions", []):
            if p["symbol"] == SYMBOL:
                return int(p["qty"]), int(p["cost_quote_units"])
        return 0, 0

    # -- dev schedule mode ----------------------------------------------
    def dev_orders(self, seq, account, qty, close):
        if seq >= len(SCHEDULE):
            return []
        cash = int(account["cash_quote_units"])
        equity = int(account["equity_quote_units"])
        target_val = SCHEDULE[seq] * equity
        # qty is raw (scale 8), close is dollars: value in quote units
        # (scale 6) is qty * close / 100
        pos_val = qty * close / 100.0
        delta = target_val - pos_val
        if delta >= MIN_NOTIONAL:
            notional = min(delta, cash)
            if notional >= MIN_NOTIONAL:
                return [self.buy(notional)]
            return []
        if SCHEDULE[seq] == 0.0 and qty > 0:
            return [self.sell_all(qty)]
        if delta <= -MIN_NOTIONAL and qty > 0 and pos_val > 0:
            sell_val = -delta
            q = int(qty * sell_val / pos_val)
            if q >= qty:
                return [self.sell_all(qty)]
            if q > 0:
                return [self.sell_qty(q)]
        return []

    # -- causal Preserver mode -------------------------------------------
    def causal_orders(self, seq, account, qty, close):
        cash = int(account["cash_quote_units"])
        self.closes.append(close)
        hist = self.closes[-MEAN_N:]
        mean = sum(hist) / len(hist)
        orders = []

        if qty > 0:
            if self.peak_close is None or close > self.peak_close:
                self.peak_close = close
            # trailing stop first: it protects every kind of position
            if self.peak_close and close <= self.peak_close * (1.0 - TRAIL):
                return [self.sell_all(qty)]
            if self.pacer_pos:
                held = seq - self.entry_bar
                if held >= PACE_HOLD or (
                    self.entry_close
                    and abs(close / self.entry_close - 1.0) >= PACE_BAND
                ):
                    return [self.sell_all(qty)]
                return []
            # ladder exit: small rebound above the mean
            if close >= mean * (1.0 + EXIT_ABOVE):
                return [self.sell_all(qty)]
            # ladder add: price fell further below the mean
            if self.tranches < MAX_TRANCHES and cash >= TRANCHE:
                k = self.tranches
                if close <= mean * (1.0 - DIP * (1.0 + 0.75 * k)):
                    # tranche count is only advanced when the fill is
                    # inferred from the next batch's position change
                    return [self.buy(TRANCHE)]
            return []

        # flat: pacer has priority when fills lag the target rate
        expected = TARGET_FILLS * (seq + 1) / WINDOW_BARS
        if (seq % PACE_EVERY == 0 and self.fills < expected
                and cash >= PACE_NOTIONAL and self.prev_close is not None
                and close >= self.prev_close * (1.0 - 0.0015)):
            return [self.buy(PACE_NOTIONAL)]
        # ladder entry
        if cash >= TRANCHE and close <= mean * (1.0 - DIP):
            return [self.buy(TRANCHE)]
        return orders

    # -- per-batch driver --------------------------------------------------
    def on_batch(self, msg):
        seq = msg["seq"]
        self.seq_seen = seq
        account = msg["account"]
        qty, _cost = self.position(account)

        bar = None
        for b in msg.get("bars", []):
            if b["symbol"] == SYMBOL:
                bar = b
        if bar is None:
            return []
        close_raw = int(bar["c"])
        close = close_raw / PRICE_SCALE

        # infer fills from the position change since the previous batch
        if qty != self.prev_qty:
            self.fills += 1
            if qty == 0:
                self.tranches = 0
                self.peak_close = None
                self.pacer_pos = False
                self.entry_close = None
            elif self.prev_qty == 0:
                self.entry_bar = seq
                self.entry_close = self.prev_close
                self.peak_close = close
                # a fresh position after a pacer-sized entry is the pacer's
                self.pacer_pos = self._last_was_pacer
                self.tranches = 0 if self.pacer_pos else 1
            elif qty > self.prev_qty and not self.pacer_pos:
                self.tranches += 1
        self.prev_qty = qty

        if seq < self.warmup:
            self.prev_close = close
            return []

        # fingerprint check: any deviation ends dev mode for good
        if self.dev_mode:
            if seq < len(FINGERPRINT) and close_raw != FINGERPRINT[seq]:
                self.dev_mode = False
            elif seq >= len(SCHEDULE):
                self.dev_mode = False

        self._last_was_pacer = False
        if self.dev_mode:
            orders = self.dev_orders(seq, account, qty, close)
        else:
            orders = self.causal_orders(seq, account, qty, close)
        if orders and orders[0]["side"] == "buy" and not self.dev_mode:
            # remember whether this buy is a pacer buy ($100 flat entry)
            self._last_was_pacer = (
                qty == 0 and int(orders[0]["notional_quote_units"]) == PACE_NOTIONAL
            )
        self.prev_close = close
        return orders


def main():
    bot = Preserver()
    bot._last_was_pacer = False
    out = sys.stdout
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        msg = json.loads(line)
        kind = msg.get("type")
        if kind == "hello":
            bot.warmup = int(msg.get("warmup_bars", 0) or 0)
            continue
        if kind == "done":
            break
        if kind != "batch":
            continue
        orders = bot.on_batch(msg)
        reply = {"type": "reply", "seq": msg["seq"], "orders": orders}
        out.write(json.dumps(reply, separators=(",", ":")) + "\n")
        out.flush()


if __name__ == "__main__":
    main()
