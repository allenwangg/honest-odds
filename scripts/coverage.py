#!/usr/bin/env python3
"""How often do the scorer's two 95% intervals hold the true gap when there are few groups?

Simulates logs where model and market are equally good, so the true gap is zero, and where
forecasts in one group share a shock. In the second world a tenth of all prices, on either side,
are stale at 0.5. No network, no keys. About a minute.

    python scripts/coverage.py
"""
import random
import sys
from pathlib import Path
from statistics import NormalDist
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from pythia import scoring as S

RUNS, DRAWS = 400, 400
cdf = NormalDist().cdf


def world(rng, k, stale):
    rows = []
    for g in range(k):
        shock = rng.gauss(0, 0.9)
        for _ in range(rng.randint(1, 9)):
            base = rng.gauss(0, 1.2)

            def price():
                if rng.random() < stale:
                    return 0.5
                return min(max(cdf(base + rng.gauss(0, 0.35)), 0.01), 0.99)
            rows.append({"group": str(g), "p_model": price(), "p_market": price(),
                         "outcome": float(base + shock + rng.gauss(0, 0.44) > 0)})
    return rows


if __name__ == "__main__":
    print(f"Share of {RUNS} simulated logs whose 95% interval holds the truth\n")
    print("| Groups | Cluster bootstrap | Leave-one-group-out | Bootstrap, stale prices | Leave-one-group-out, stale prices |")
    print("|---|---|---|---|---|")
    for k in (4, 6, 8, 10, 20, 40):
        cells = []
        for stale in (0.0, 0.1):
            rng, hit = random.Random(k), [0, 0]
            for seed in range(RUNS):
                rows = world(rng, k, stale)
                for i, b in enumerate((S.cluster_bootstrap(rows, DRAWS, seed), S.group_interval(rows))):
                    hit[i] += b["lo"] <= 0 <= b["hi"]
            cells += [f"{h / RUNS:.0%}" for h in hit]
        print(f"| {k} | " + " | ".join(cells) + " |", flush=True)
