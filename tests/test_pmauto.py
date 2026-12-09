"""盤前自動挑版本（arm/lab/pmauto.py；規格 pmautospec VER 1；docs/lab_premarket_plan.md 第 18 節）。"""
import math

import numpy as np

from arm.lab import pmauto as L
from arm.lab import pmautospec as S


def _rows(n=400, seed=1, beta=1.0):
    rng = np.random.default_rng(seed)
    out = []
    for i in range(n):
        c, em = 20000.0, 200.0
        dlt = rng.normal(0, 150)
        o = c + beta * dlt + rng.normal(0, 40)
        out.append({"d": f"2020-{1 + i // 28:02d}-{1 + i % 28:02d}" if i < 336 else f"2021-{1 + (i - 336) // 28:02d}-{1 + (i - 336) % 28:02d}",
                    "o": o, "c": c, "em": em, "e1": c + dlt, "e2": c + dlt, "hi": o + 100, "lo": o - 100})
    return out


def test_pick_needs_five_percent():
    a, b = "b1.0", "b0.8"
    assert L._pick({a: 100.0, b: 96.0}, a) == (a, None)
    new, why = L._pick({a: 100.0, b: 95.0}, a)
    assert new == b and "低 5%" in why
    assert L._pick({a: 100.0, b: 100.0}, a)[0] == a
    assert L._pick({a: math.nan, b: 1.0}, a)[0] == a


def test_interval_score_minimised_at_p80():
    e = np.random.default_rng(0).normal(0, 1, 20000)
    hs = np.linspace(0.5, 2.5, 81)
    best = hs[int(np.argmin([np.mean([L.iscore(h, x, 1.0) for x in e]) for h in hs]))]
    assert abs(best - np.percentile(np.abs(e), 80)) < 0.06


def test_simulate_uses_only_past_and_finds_better_beta():
    rs = _rows(beta=0.7)
    sim = L.simulate(rs, "A", auto_point=True, auto_range=False)
    assert sim["pt"][0] == S.LIVE_PT and sim["rg"][-1] == S.LIVE_RG
    assert sim["pt"][-1].startswith("b0.7")                     # 真實是 7 成：會換過去
    # 只用過去：改掉最後一天的結果，前面每一天挑的版本都不變
    rs2 = [dict(r) for r in rs]
    rs2[-1]["o"] += 5000
    sim2 = L.simulate(rs2, "A", auto_point=True, auto_range=True)
    sim1 = L.simulate(rs, "A", auto_point=True, auto_range=True)
    assert sim1["pt"] == sim2["pt"] and sim1["rg"] == sim2["rg"]


def test_run_shape(monkeypatch):
    monkeypatch.setattr(L, "rows", lambda root, log=print: _rows(n=700))
    out = L.run("x", log=lambda s: None)
    assert out["ver"] == S.VER and set(out["stages"]) == {"A", "B"}
    for st in out["stages"].values():
        assert st["point"]["verdict"] in ("過", "沒過") and st["range"]["verdict"] in ("過", "沒過")
