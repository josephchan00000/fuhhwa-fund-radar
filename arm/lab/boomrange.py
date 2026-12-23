"""新飆股（N8）與台股交易計畫「過去照做」的範圍：tw-superstock-lab/reports/N8_range.json（scripts/run_n8_range.py，算 100 次）。

只抱 8 檔，名單差一點成績就差很多，頁面上一律寫範圍；要放完整一套數字（交易計畫的細節、圖）就用排中間的那一次，
不用回測最早那一次——它剛好比較好看（wiki/lab/boom-live.md「踩過的坑」）。只用標準庫。
"""
from __future__ import annotations

import json
from pathlib import Path

FILE = Path(__file__).resolve().parents[2] / "tw-superstock-lab" / "reports" / "N8_range.json"


def load() -> dict:
    try:
        d = json.loads(FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return d if (d.get("boom") or {}).get("cagr") and (d.get("plan") or {}).get("cagr") else {}


def txt(k: str = "boom") -> dict | None:
    """k＝boom（那本帳自己）／plan（整個台股計畫）→ {"yr": "29～48%", "mid": "37%", "mdd": "49%",
    "mr": "44～56%", "deep": 0.5627（十次裡最慘那次）, "beat": 93, "n": 100}；yr、mr＝100 次的中間八成。沒有檔案＝None。"""
    d = load()
    if not d:
        return None
    c, m = d[k]["cagr"], d[k]["mdd"]
    return {"yr": f"{c[0] * 100:.0f}～{c[2] * 100:.0f}%", "mid": f"{c[1] * 100:.0f}%", "mdd": f"{m[1] * 100:.0f}%",
            "mr": f"{m[0] * 100:.0f}～{m[2] * 100:.0f}%", "deep": m[2], "beat": d[k]["beat"], "n": d["n"]}


def mid(R: dict | None) -> dict | None:
    """core_research.json（回測最早那一次）→ 台股計畫換成 100 次裡報酬排中間的那一次，其他照原本；給頁面用，研究與熔斷線不經過這裡。"""
    m = load().get("mid")
    tw = ((R or {}).get("mk") or {}).get("tw") or {}
    old = (tw.get("sc") or {}).get("plan")
    if not m or not old:
        return R
    if any(m.get(k) != old.get(k) for k in ("core", "sleeve", "a", "b")):          # 計畫改過版、只重跑了 run_core.py：不能拿舊計畫的 100 次來寫
        print("[新飆股範圍] N8_range.json 和 core_research.json 不是同一個計畫，請重跑 run_n8_range.py（這次用研究檔那一次）")
        return R
    return {**R, "mk": {**R["mk"], "tw": {**tw, "sc": {**tw["sc"], "plan": {**old, **m}}}}}
