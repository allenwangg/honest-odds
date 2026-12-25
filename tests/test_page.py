#!/usr/bin/env python3
"""The numbers written into index.html match the forecast log, and the dashboard's recorded
snapshot has what the dashboard reads. No network, no keys."""
import json
import re
import sys
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from pythia import scoring as S

page = re.sub(r"\s+", " ", (ROOT / "index.html").read_text())
rows = S.load(ROOT / "data" / "forecasts_scored.jsonl")
clean = [r for r in rows if not r["stale_quote"]]


def better(rs):
    return f"{-100 * S.gap(rs) / S.brier(rs, 'p_market'):.0f}%"


assert f">All {len(rows)}<" in page and f"Drop the {len(rows) - len(clean)} stale quotes" in page
assert f"repeat({len(rows)}," in page
assert f"It looked {better(rows)} better" in page and f'id="pct">{better(rows)}<' in page
assert f"{len(rows)} forecasts in {len(S.groups(rows))} independent groups. The 95% interval includes zero" in page
assert S.group_interval(rows)["lo"] < 0 < S.group_interval(rows)["hi"]
for df, t in enumerate(json.loads(re.search(r"T95=(\[[^\]]*\])", page)[1])):
    assert df < 2 or abs(t - S.t_quantile(0.975, df)) < 6e-4, df
assert f"was {S.brier(clean, 'p_model'):.4f} against the market’s {S.brier(clean, 'p_market'):.4f}" in page
assert f"{better(clean)} lower, but {len(clean)} forecasts in {len(S.groups(clean))} independent groups" in page
assert f"About {S.power(clean)['needed'][0.02]} groups" in page
assert any(r["group"] == "QQQ 2026-09-01" for r in clean)

sample = json.loads((ROOT / "dashboard" / "sample-state.json").read_text())
assert {"ts", "market", "account", "gates", "equity_history", "positions", "decisions"} <= set(sample)
print("index.html matches data/forecasts_scored.jsonl")
