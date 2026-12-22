"""新飆股（N8）對名單的敏感度：每一筆上名單的紀錄隨機少一成，重跑 W10 的引擎 N 次，看年化與最大回落落在哪裡。

只是檢查，不拿來挑做法、不寫任何結果檔（2026-12-23 自評第十三輪；結果記在 ../docs/lab_boom_v2_plan.md 第 11 節）。
    python3 scripts/check_n8_sense.py [次數，預設 50]      （50 次約 5 分鐘）
"""
from __future__ import annotations

import statistics as st
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))

import run_w7 as W7  # noqa: E402
import run_w10 as W10  # noqa: E402

WAYS = ("s8-new-off-h60", "cur-new-off-h60", "s10-new-off-h60", "s8-rs-off-h60", "cur-rs-off-h60", "s10-rs-off-h60")      # 第一個＝現在用的
DROP, SEEDS = 0.10, (1, 2)


def main(n: int = 50) -> None:
    P = W10.prep()
    full = P["mask"]
    out: dict[str, list] = {w: [] for w in WAYS}
    for seed in SEEDS:
        rng = np.random.default_rng(seed)
        for _ in range(n // len(SEEDS)):
            mk = full & (rng.random(full.shape) >= DROP)
            for w in WAYS:
                c = W7.curve_stats(W10.run(P["ctx"], mk, P["wk"], W10.pick_g(w), W10.S.START).equity)
                out[w].append((c["cagr"]["all"] * 100, c["mdd"]["all"] * 100))
    for w in WAYS:
        c = W7.curve_stats(W10.run(P["ctx"], full, P["wk"], W10.pick_g(w), W10.S.START).equity)
        y = sorted(x for x, _ in out[w])
        print(f"{w}：名單不動 {c['cagr']['all'] * 100:.1f}%；少一成 中位 {st.median(y):.1f}%、八成在 {y[len(y) // 10]:.1f}～{y[len(y) * 9 // 10]:.1f}%、"
              f"最慘回落中位 {st.median(m for _, m in out[w]):.1f}%", flush=True)


if __name__ == "__main__":
    main(int(sys.argv[1]) if len(sys.argv) > 1 else 50)
