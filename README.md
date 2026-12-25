# Honest Odds

*Formerly **Pythia**. Code paths keep the old name (`pythia/`, `python -m pythia.scoring`), so nothing breaks.*

[![tests](https://github.com/allenwangg/honest-odds/actions/workflows/tests.yml/badge.svg)](https://github.com/allenwangg/honest-odds/actions/workflows/tests.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)

**Did your forecaster really beat the market, or did a few bad quotes do it?** This repository has two parts:

1. **A scoring tool you can use on any forecast log.** It has no dependencies. It shows which
   forecasts carry a result, whether the result survives treating related forecasts as one,
   and how much data would settle it. [Install it and see the format](#use-it-on-your-own-forecasts).
2. **The case study that made it necessary:** a Claude agent that forecast SPY and QQQ closes
   against the options market. It first looked 72% better than the market. Removing four stale
   quotes cut that to 44%, on too little data to call it a real difference.

## The case study

Honest Odds reads the market's probability that SPY or QQQ closes above a strike straight off the
option chain (Breeden–Litzenberger, `P(S > K) ≈ −∂C/∂K`), asks Claude for its own calibrated
probability of the same event, journals both *before* the event resolves, and trades only
when the gap survives eight hard-coded risk gates. Every forecast, including the ones it
didn't trade, is later graded with the Brier score against the market's own number.

Built solo in one week for the Alpaca AI Trading Agents Hackathon (Aug 31 – Sep 4, 2026).
Paper trading only: the client is hard-coded `paper=True`. Contest-week runbooks, posts and
video assets are archived in [archive/hackathon/](archive/hackathon/).

## Result, honestly stated

| 33 resolved forecasts, SPY + QQQ, Aug 31 – Sep 3 2026, 6 independent groups | Brier ↓ |
|---|---|
| Market (option-chain mid) | 0.0317 |
| Honest Odds (Claude) | 0.0177 |
| Difference, with 95% cluster-bootstrap interval | −0.0140 [−0.0409, +0.0073] |

- **No clear difference yet.** Honest Odds scored lower, but strikes that share one close are
  not independent, so the unit is the symbol×day group, and with 6 groups the interval
  includes zero (11% of resamples at or above it). One group, QQQ on Sep 1, carries most of
  the gap: dropping it changes the difference by +0.0115 of the −0.0140. Detecting a true
  improvement of 0.02 per group at 80% power would take about 38 groups; this week had 6.
- **The published headline was 0.0159 vs 0.0566 (72% lower) on 37 forecasts.** Four of those
  were stale 0DTE quotes (~0.49 on strikes 1–2.5% in the money) that Honest Odds flagged as stale
  at the time. Counting a flagged data error as a forecasting win overstates the result, so the
  numbers above exclude them. Both versions, and the script that produces them, are in
  [CALIBRATION.md](CALIBRATION.md#robustness-check-what-survives-removing-stale-quotes).
- **Where the gap comes from:** mostly far-from-the-money strikes, where chain mid-prices
  are noisy and Honest Odds correctly pushed them toward 0 or 1. On the 6 interior questions
  (market 15–85%) the gap is 29%.
- **The finding I'd act on:** when Honest Odds was more *bearish* than the chain it scored 11%
  *worse* (n = 16), and a put spread is a bearish bet, so the trade filter fired on the
  model's weak side. Two of its three worse-than-market forecasts were trades.
- **Limits:** one up-trending week, two symbols, paper trading. This is evidence worth
  testing, not an established edge.
- Paper account: +6.8% on the week under a deliberately aggressive contest risk profile.
  One week of P&L says little; the Brier scores are the measurement that matters.

Reproduce offline, no keys: `python scripts/robustness.py`.

## Use it on your own forecasts

The scoring checks are a standalone module with no dependencies. Give it any log of resolved
binary forecasts (yours, a model's, a benchmark run) next to a market or baseline price:

```bash
pip install git+https://github.com/allenwangg/honest-odds     # Python 3.10+, installs nothing else
honest-odds-score my_forecasts.jsonl
honest-odds-score my_forecasts.jsonl --exclude-flag stale_quote   # pre-registered exclusions
```

The file has one JSON object per line. `group` is the unit of independence: forecasts that
resolve on the same event share one.

```json
{"id": "q1", "group": "election-a", "p_model": 0.72, "p_market": 0.65, "outcome": 1}
{"id": "q2", "group": "election-a", "p_model": 0.31, "p_market": 0.40, "outcome": 0}
{"id": "q3", "group": "rate-decision", "p_model": 0.10, "p_market": 0.12, "outcome": 0}
```

From a clone, `python -m pythia.scoring` does the same without installing, and
`python tests/test_scoring.py` is an offline self-check.

It reports Brier for both sides, **which rows and groups carry the result** (leave-one-out),
a cluster-bootstrap interval, **how many groups you'd need** to settle it, and a calibration
table. Run on Honest Odds's own log (`data/forecasts_scored.jsonl`), the leave-one-out check puts
the four stale quotes at the top of the list without being told about them. That is the
check that should have run before the 72% was published.

**Where this fits in current research, and the pre-registered next experiments** (leakage-free
forecasting, benchmark quality, a power analysis, and calibration under user pushback):
[RESEARCH.md](RESEARCH.md).

## How it works

Under the risk-neutral measure, `P(S > K at expiry) ≈ −dC/dK`. A tight call
spread around K is a binary contract on that event, and its price/width ratio
is the market's probability quote. Honest Odds computes that quote across strikes,
asks Claude for an independent, calibrated estimate of the same probabilities,
and trades the divergence with defined-risk debit spreads — every decision
gated, journaled, and narrated.

The math is 1970s-vintage on purpose — Breeden–Litzenberger, Girsanov,
proper scoring rules — with every identity mapped to the module that
implements it in **THEORY.md**. The novelty is the P̂ estimator and the
verification loop, not the calculus.

```
 chain ──► implied curve ──► Claude assessment ──► divergence ──► structure
 (Alpaca    (−dC/dK, put      (independent P,       (|edge| ≥      (call/put debit
  options    cross-check,      confidence,           threshold)     spread bracketing
  data API)  no-arb clean)     rationale, JSON)                     the strike)
                                                                        │
 dashboard ◄── state.json ◄── journal ◄── execution ◄── RISK GATES ◄────┘
 (ops console)               (JSONL +     (MLEG limit   (G1..G8 — all
                              fund        orders,        must pass)
                              letters)    idempotent)
```

## Quickstart

```bash
# 0. Python 3.10+
pip install -r requirements.txt
cp .env.example .env          # paste keys from your DEDICATED competition
                              # paper account + an Anthropic API key

# 1. Offline proof — no keys, no network: every unit test, then the FULL pipeline
for t in tests/test_*.py; do python "$t" || break; done
python run.py --selftest      # writes to a temp folder, never the live journal

# 2. Account readiness (equity == $100k, options level 3 for spreads)
python scripts/setup_account_check.py

# 3. Watch it think without trading
python run.py --once --dry-run

# 4. Dashboard (from repo root; state.json is written by each cycle)
python -m http.server 8787    # open http://localhost:8787/dashboard/

# 5. Trade the day
python run.py --loop --config config.contest.yaml

# Controls
touch KILL                    # instant halt of new entries (gate G6)
python run.py --flatten       # close everything, cancel open orders
python run.py --letter        # Claude writes today's fund letter from the journal
```

## Risk gates

G1 defined-risk only · G2 per-trade budget · G3 portfolio heat · G4 daily
circuit breaker · G5 liquidity · G6 kill switch · G7 concentration ·
G8 sanity (edge must survive the actual entry price). All eight in
`pythia/risk.py`, all exercised by `tests/test_risk.py`, all dumb on purpose —
the LLM can be wrong; the gates can't be argued with. `config.yaml` is the
sane profile; `config.contest.yaml` raises the caps for a 4-day leaderboard
and says so out loud.

## Repo map

```
run.py                  CLI: --once --loop --dry-run --flatten --letter
config.yaml             sane profile · config.contest.yaml  contest profile
pythia/
  market_data.py        chains, OCC parsing, expiry selection, spot/bars
  implied.py            the math: −dC/dK curves, blending, event strikes
  analyst.py            Claude-as-forecaster, strict JSON, fail-closed
  divergence.py         edge scoring and ranking
  structures.py         debit spreads bracketing the strike, Kelly-lite sizing
  risk.py               gates G1–G8, circuit breaker, kill switch
  execution.py          MLEG orders, idempotent ids, flatten
  journal.py            decisions.jsonl + Claude-written fund letters
  state.py              dashboard/state.json writer
  scheduler.py          the cycle and the RTH loop
dashboard/index.html    ops console (serve repo root, open /dashboard/)
tests/                  offline: curve math vs Black-Scholes, all 8 gates
notes/macro.md          human-maintained catalyst calendar → analyst prompt
mcp/README.md           Claude-over-MCP supervision setup
WRITEUP.md              the one-page hackathon write-up
CALIBRATION.md          Brier scores vs the market, plus the robustness check
scripts/robustness.py   offline re-scoring (data/closes.json holds settlement prices)
pythia/scoring.py       reusable scoring checks for any forecast log (python -m pythia.scoring)
THEORY.md               the stochastic-calculus grounding, module-mapped
RESEARCH.md             related work (2024-2026) and pre-registered next experiments
archive/hackathon/      contest-week runbooks, compliance checklist, posts, video assets
```

*Honest Odds is a hackathon competition system for simulated funds. It is not
investment advice, and its contest risk profile is tuned for a paper
leaderboard, not for real capital.*
