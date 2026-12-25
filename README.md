# Honest Odds

*Formerly **Pythia**. Code paths keep the old name (`pythia/`, `python -m pythia.scoring`), so nothing breaks.*

[![tests](https://github.com/allenwangg/honest-odds/actions/workflows/tests.yml/badge.svg)](https://github.com/allenwangg/honest-odds/actions/workflows/tests.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)

**Did your forecaster really beat the market, or did a few bad quotes do it?** This repository has two parts:

1. **A scoring tool you can use on any forecast log.** It has no dependencies. It shows which
   forecasts carry a result, whether the result survives treating related forecasts as one,
   and how much data would settle it. [Install it and see the format](#use-it-on-your-own-forecasts), or
   [score a log in your browser](https://allenwangg.github.io/honest-odds/) without installing anything.
2. **The case study that made it necessary:** a Claude agent that forecast SPY and QQQ closes
   against the options market. It first looked 72% better than the market. Removing four stale
   quotes cut that to 44%, on too little data to call it a real difference.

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
an interval that stays honest with few groups, **how many groups you'd need** to settle it, and a calibration
table. Run on Honest Odds's own log (`data/forecasts_scored.jsonl`), the leave-one-out check puts
the four stale quotes at the top of the list without being told about them. That is the
check that should have run before the 72% was published.

[docs/RESEARCH.md](docs/RESEARCH.md) says where this fits in current research and lists the
pre-registered next experiments.

## The case study

The forecaster reads the market's probability that SPY or QQQ closes above a strike straight off
the option chain (Breeden–Litzenberger, `P(S > K) ≈ −∂C/∂K`) and asks Claude for its own
probability of the same event. It records both *before* the event resolves, and trades only when
the gap passes eight hard-coded risk gates. Every forecast, traded or not, is later graded with
the Brier score against the market's own number.

Built solo in one week for the Alpaca AI Trading Agents Hackathon (Aug 31 – Sep 4, 2026). Paper
trading only: the client is hard-coded `paper=True`.

## Result, honestly stated

| 33 resolved forecasts, SPY + QQQ, Aug 31 – Sep 3 2026, 6 independent groups | Brier ↓ |
|---|---|
| Market (option-chain mid) | 0.0317 |
| Honest Odds (Claude) | 0.0177 |
| Difference, with 95% leave-one-group-out interval | −0.0140 [−0.0446, +0.0166] |
| The same, with a cluster bootstrap (too narrow for 6 groups) | −0.0140 [−0.0409, +0.0073] |

- **No clear difference yet.** Honest Odds scored lower, but strikes that share one close are
  not independent, so the unit is the symbol×day group, and with 6 groups the interval
  includes zero (11% of bootstrap resamples at or above it). One group, QQQ on Sep 1, carries most of
  the gap: dropping it changes the difference by +0.0115 of the −0.0140. Detecting a true
  improvement of 0.02 per group at 80% power would take about 38 groups; this week had 6.
- **The published headline was 0.0159 vs 0.0566 (72% lower) on 37 forecasts.** Four of those
  were stale 0DTE quotes (~0.49 on strikes 1–2.5% in the money) that Honest Odds flagged as stale
  at the time. Counting a flagged data error as a forecasting win overstates the result, so the
  numbers above exclude them. Even with them counted, the difference was never clear:
  −0.0407 [−0.0981, +0.0166] over 8 groups. The bootstrap interval, [−0.1118, −0.0065], suggested
  otherwise, because with 6 to 10 groups a 95% bootstrap interval held the truth only 83% to 90% of
  the time in simulation (`python scripts/coverage.py`). Both versions, and the script that produces them, are in
  [CALIBRATION.md](docs/CALIBRATION.md#robustness-check-what-survives-removing-stale-quotes).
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

Reproduce offline, no keys: `python scripts/robustness.py`, and `python -m pythia.scoring` on the log.

## How the agent works

```
 chain ──► implied curve ──► Claude assessment ──► divergence ──► structure
 (Alpaca    (−dC/dK, put      (independent P,       (|edge| ≥      (call/put debit
  options    cross-check,      confidence,           threshold)     spread bracketing
  data API)  no-arb clean)     rationale, JSON)                     the strike)
                                                                        │
 dashboard ◄── state.json ◄── journal ◄── execution ◄── RISK GATES ◄────┘
 (ops console)               (JSONL +     (MLEG limit   (G1..G8, all
                              fund        orders,        must pass)
                              letters)    idempotent)
```

A tight call spread around a strike is a binary contract on closing above it, so its price divided
by its width is the market's probability. [docs/THEORY.md](docs/THEORY.md) maps each formula to the
module that implements it.

The eight gates are in `pythia/risk.py` and are tested in `tests/test_risk.py`: defined risk only,
per-trade budget, portfolio heat, daily circuit breaker, liquidity, kill switch, concentration, and
a sanity check that the edge survives the actual entry price. The model cannot override them.

## Run the agent

The self-test needs no keys and no network:

```bash
pip install -r requirements.txt          # Python 3.10+
for t in tests/test_*.py; do python "$t" || break; done
python run.py --selftest                 # full pipeline in a temp folder, never the live journal
```

With Alpaca **paper** keys and an Anthropic key in `.env` (copy `.env.example`):

```bash
python scripts/setup_account_check.py    # is the paper account ready?
python run.py --once --dry-run           # one cycle, no orders
python run.py --loop                     # trade the day on paper
python run.py --flatten                  # close everything and cancel open orders
touch KILL                               # stop new entries at once
python -m http.server 8787               # dashboard at http://localhost:8787/dashboard/
```

Before the first cycle the dashboard shows `dashboard/sample-state.json`, a labelled snapshot from
the contest week.

`config.yaml` is the default risk profile. `config.contest.yaml` is the more aggressive one used in
the contest, where a paper loss cost nothing.

## What is in here

| Path | Contents |
|---|---|
| `pythia/scoring.py` | The scoring tool, with no dependencies |
| `pythia/` | The agent: market data, implied probabilities, Claude's estimate, risk gates, execution |
| `scripts/` | `robustness.py` re-scores the case study offline. The others need Alpaca keys |
| `data/` | The scored forecasts and the settlement prices with their sources |
| `journal/` | Every decision, written before its outcome was known |
| `index.html` | The [project page](https://allenwangg.github.io/honest-odds/): the case study as a chart you can edit, and the scoring tool in the browser |
| `dashboard/` | The agent's console, with a recorded snapshot |
| `tests/` | Offline checks, including one that ties the numbers above to the data |
| [`docs/CALIBRATION.md`](docs/CALIBRATION.md) | The full scoring, original and corrected |
| [`docs/RESEARCH.md`](docs/RESEARCH.md) | Related work and pre-registered next experiments |
| [`docs/WRITEUP.md`](docs/WRITEUP.md) | The one-page hackathon write-up |
| [`docs/mcp-supervision.md`](docs/mcp-supervision.md) | Supervising the account from Claude over MCP |
| [`archive/hackathon/`](archive/hackathon/) | Contest-week runbooks, configs, scripts, posts and video assets |

*This is a hackathon project for simulated funds. It is not investment advice.*
