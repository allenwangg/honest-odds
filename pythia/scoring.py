"""Score a probability forecaster against a market benchmark, and check whether the result is real.

Standard library only, no keys, no network. Works on any forecast log, not just Pythia's.

Input: JSONL, one resolved binary forecast per line:
    {"id": "SPY>757@2026-09-01", "group": "SPY 2026-09-01",
     "p_model": 0.94, "p_market": 0.874, "outcome": 1}
`group` is the unit of independence: forecasts that resolve on the same draw
(strikes on one close, questions about one election) share a group.

    python -m pythia.scoring data/forecasts_scored.jsonl
    python -m pythia.scoring my_log.jsonl --exclude-flag stale_quote --seed 1

The report answers, in order:
  1. Brier for model and market, and the difference.
  2. Is it driven by a few rows? (leave-one-out influence, by row and by group)
  3. Does it survive treating groups as the unit? (leave-one-group-out interval, cluster bootstrap)
  4. How much data would settle it? (power from the between-group spread)
  5. Is the model calibrated? (reliability table)
"""
from __future__ import annotations

import argparse
import json
import math
import random
import statistics
from collections import defaultdict
from pathlib import Path

Z_ALPHA, Z_POWER = 1.96, 0.84          # two-sided 5%, 80% power


def brier(rows: list[dict], key: str) -> float:
    return sum((r[key] - r["outcome"]) ** 2 for r in rows) / len(rows)


def gap(rows: list[dict]) -> float:
    """Brier(model) - Brier(market). Negative means the model is better."""
    return brier(rows, "p_model") - brier(rows, "p_market")


def groups(rows: list[dict]) -> dict[str, list[dict]]:
    out: dict[str, list[dict]] = defaultdict(list)
    for r in rows:
        out[str(r.get("group", r.get("id")))].append(r)
    return dict(out)


def influence(rows: list[dict], by_group: bool = False, top: int = 5) -> list[tuple[str, float]]:
    """How much the pooled gap moves toward zero (or past it) when each row/group is dropped.

    Positive = dropping it makes the model look worse, i.e. it was carrying the result."""
    base = gap(rows)
    units = groups(rows).items() if by_group else [(str(r.get("id", i)), [r]) for i, r in enumerate(rows)]
    out = []
    for name, members in units:
        rest = [r for r in rows if not any(r is m for m in members)]
        if rest:
            out.append((name, gap(rest) - base))
    return sorted(out, key=lambda x: -x[1])[:top]


def cluster_bootstrap(rows: list[dict], n: int = 20000, seed: int = 0) -> dict:
    g = list(groups(rows).values())
    rng = random.Random(seed)
    draws = sorted(gap([r for grp in rng.choices(g, k=len(g)) for r in grp]) for _ in range(n))
    return {"lo": draws[int(0.025 * n)], "hi": draws[int(0.975 * n) - 1],
            "p_ge_0": sum(d >= 0 for d in draws) / n, "groups": len(g)}


def t_quantile(p: float, df: int) -> float:
    """Quantile of Student's t for p > 0.5, by bisection on a numerically integrated density."""
    c = math.exp(math.lgamma((df + 1) / 2) - math.lgamma(df / 2)) / math.sqrt(df * math.pi)

    def cdf(x: float, n: int = 400) -> float:       # Simpson's rule after t = sqrt(df) * tan(a)
        top = math.atan(x / math.sqrt(df))
        f = [math.cos(top * i / n) ** (df - 1) for i in range(n + 1)]
        area = (f[0] + f[-1] + 4 * sum(f[1:-1:2]) + 2 * sum(f[2:-1:2])) * top / n / 3
        return 0.5 + c * math.sqrt(df) * area
    lo, hi = 0.0, 1.0
    while cdf(hi) < p:
        hi *= 2
    for _ in range(60):
        mid = (lo + hi) / 2
        lo, hi = (mid, hi) if cdf(mid) < p else (lo, mid)
    return (lo + hi) / 2


def group_interval(rows: list[dict], level: float = 0.95) -> dict | None:
    """Leave-one-group-out (jackknife) interval for the gap, with a t quantile for the few groups.

    The cluster bootstrap is too narrow when there are few groups: scripts/coverage.py finds that
    its 95% interval holds the truth 83% of the time with 6 groups, and this one 94%."""
    parts = [(gap(v) * len(v), len(v)) for v in groups(rows).values()]
    k, total, n = len(parts), sum(d for d, _ in parts), len(rows)
    if k < 3:
        return None
    left_out = [(total - d) / (n - m) for d, m in parts]
    mean = sum(left_out) / k
    half = t_quantile((1 + level) / 2, k - 1) * math.sqrt((k - 1) / k * sum((x - mean) ** 2 for x in left_out))
    return {"lo": total / n - half, "hi": total / n + half, "groups": k}


def power(rows: list[dict], effects: tuple[float, ...] = (0.01, 0.02)) -> dict:
    """Groups needed to detect a per-group Brier improvement, from the observed between-group s.d."""
    per_group = [gap(v) for v in groups(rows).values()]
    if len(per_group) < 3:
        return {"groups": len(per_group), "sd": None, "needed": {}}
    sd = statistics.stdev(per_group)
    return {"groups": len(per_group), "mean": statistics.mean(per_group), "sd": sd,
            "needed": {e: math.ceil(((Z_ALPHA + Z_POWER) * sd / e) ** 2) for e in effects}}


def reliability(rows: list[dict], key: str = "p_model", bins: int = 5) -> list[dict]:
    out = []
    for b in range(bins):
        lo, hi = b / bins, (b + 1) / bins
        sel = [r for r in rows if lo <= r[key] < hi or (b == bins - 1 and r[key] == 1.0)]
        if sel:
            out.append({"bin": f"{lo:.1f}-{hi:.1f}", "n": len(sel),
                        "mean_p": sum(r[key] for r in sel) / len(sel),
                        "observed": sum(r["outcome"] for r in sel) / len(sel)})
    return out


def report(rows: list[dict], title: str = "Forecast scoring report", seed: int = 0) -> str:
    bm, bp = brier(rows, "p_market"), brier(rows, "p_model")
    boot, pw = cluster_bootstrap(rows, seed=seed), power(rows)
    L = [f"# {title}", "",
         f"{len(rows)} resolved forecasts in {boot['groups']} independent groups.", "",
         "| | Brier (lower is better) |", "|---|---|",
         f"| Market | {bm:.4f} |", f"| Model | {bp:.4f} |",
         f"| Difference | {bp - bm:+.4f} ({100 * (bp - bm) / bm:+.0f}%) |" if bm else "", "",
         "## Is it driven by a few forecasts?", "",
         "Change in the gap if each one is dropped (positive = it was carrying the result):", ""]
    for name, d in influence(rows):
        L.append(f"- row `{name}`: {d:+.4f}")
    for name, d in influence(rows, by_group=True, top=3):
        L.append(f"- group `{name}`: {d:+.4f}")
    L += ["", "## Does it survive treating groups as the unit?", ""]
    if fair := group_interval(rows):
        clear = fair["lo"] > 0 or fair["hi"] < 0
        L += [f"95% interval for Brier(model) - Brier(market), leaving out one group at a time: "
              f"[{fair['lo']:+.4f}, {fair['hi']:+.4f}]. "
              + ("It leaves out zero, so the difference is clear at this level." if clear else
                 "It includes zero, so this is not a clear difference."), ""]
    else:
        L += ["Too few groups for an interval: at least 3 are needed.", ""]
    if ungrouped := sum(bool(r.get("_ungrouped")) for r in rows):
        L += [f"{ungrouped} of {len(rows)} rows have no `group`, so each counts as independent. If some of them "
              "resolve on the same event, the intervals are too narrow.", ""]
    L += [f"Cluster bootstrap 95% interval for Brier(model) - Brier(market): "
          f"[{boot['lo']:+.4f}, {boot['hi']:+.4f}]; {boot['p_ge_0']:.1%} of resamples at or above zero."
          + (" With this few groups the bootstrap interval is too narrow; use the one above." if boot["groups"] < 20 else ""), ""]
    if pw["sd"] is not None:
        L += ["## How much data would settle it?", "",
              f"Between-group s.d. of the gap: {pw['sd']:.4f} (mean {pw['mean']:+.4f}, from {pw['groups']} groups)."]
        for e, k in pw["needed"].items():
            L.append(f"- detect a true improvement of {e} per group at 80% power: ~{k} groups")
        L.append("")
    L += ["## Calibration of the model", "", "| Stated p | n | Mean stated | Observed |", "|---|---|---|---|"]
    for b in reliability(rows):
        L.append(f"| {b['bin']} | {b['n']} | {b['mean_p']:.2f} | {b['observed']:.2f} |")
    return "\n".join(l for l in L if l is not None) + "\n"


def load(path: str | Path) -> list[dict]:
    rows = []
    for n, line in enumerate(Path(path).read_text(encoding="utf-8-sig").splitlines(), 1):
        if not line.strip():
            continue
        try:
            r = json.loads(line)
        except json.JSONDecodeError as e:
            raise ValueError(f"line {n} is not valid JSON ({e.msg}); the file needs one JSON object per line") from None
        if not isinstance(r, dict):
            raise ValueError(f"line {n} is not a JSON object; the file needs one JSON object per line")
        for k in ("p_model", "p_market", "outcome"):
            if k not in r:
                raise ValueError(f"line {n} has no {k}")
            try:
                r[k] = float(r[k])
            except (TypeError, ValueError):
                raise ValueError(f"line {n}: {k} is {r[k]!r}, not a number") from None
        if not (0 <= r["p_model"] <= 1 and 0 <= r["p_market"] <= 1):
            raise ValueError(f"line {n}: p_model and p_market must be between 0 and 1")
        if r["outcome"] not in (0.0, 1.0):
            raise ValueError(f"line {n}: outcome must be 0 or 1; leave out questions that have not resolved")
        r.setdefault("id", f"line {n}")
        if r.get("group") is None:
            r["group"], r["_ungrouped"] = f"line {n}", True
        rows.append(r)
    if not rows:
        raise ValueError("the file has no forecasts in it")
    return rows


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("path")
    ap.add_argument("--exclude-flag", action="append", default=[],
                    help="drop rows where this field is true (set it before outcomes are known)")
    ap.add_argument("--title", default="Forecast scoring report")
    ap.add_argument("--seed", type=int, default=0)
    a = ap.parse_args(argv)
    try:
        rows = [r for r in load(a.path) if not any(r.get(f) for f in a.exclude_flag)]
    except (OSError, ValueError) as e:
        raise SystemExit(f"honest-odds-score: {e}") from None
    if not rows:
        raise SystemExit("honest-odds-score: every forecast was excluded")
    print(report(rows, a.title, a.seed))


if __name__ == "__main__":
    main()
