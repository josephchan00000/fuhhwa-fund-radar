"""新飆股（N8）與台股交易計畫「過去照做」的範圍：tw-superstock-lab/reports/N8_range.json（scripts/run_n8_range.py，算 100 次）。

只抱 8 檔，名單差一點成績就差很多，頁面上一律寫範圍，不寫回測那一次的數字（wiki/lab/boom-live.md「踩過的坑」）。只用標準庫。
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
    """k＝boom（那本帳自己）／plan（整個台股計畫）→ {"yr": "29～47%", "mid": "37%", "mdd": "52%", "m": 0.5155, "beat": 92, "n": 100}；沒有檔案＝None。"""
    d = load()
    if not d:
        return None
    c, m = d[k]["cagr"], d[k]["mdd"]
    return {"yr": f"{c[0] * 100:.0f}～{c[2] * 100:.0f}%", "mid": f"{c[1] * 100:.0f}%", "mdd": f"{m[1] * 100:.0f}%", "m": m[1], "beat": d[k]["beat"], "n": d["n"]}
