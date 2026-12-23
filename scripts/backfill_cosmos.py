#!/usr/bin/env python3
"""宇宙策略（docs/lab_cosmos_plan.md）要的外部日線：七個從沒看過的市場（cosmospec.FRESH_YH）＋對照用的期貨與正 2 ETF（YH_CHECK）。

只在 CI 跑（lab_backfill.yml 的 cosmos 模式）；Yahoo 日線 → data/lab/cosmos/{代號}.json，{日期: 收盤}；ETF 用含息還原價。
抓一次就好，研究重跑才需要再抓；抓不到的保留舊檔、印出原因。
"""
from __future__ import annotations

import json
import sys
import time
import urllib.parse
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from arm.lab import cosmospec as S                        # noqa: E402
from arm.lab import heatfetch_us as F                     # noqa: E402

OUT = ROOT / "data" / "lab" / "cosmos"


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    bad = 0
    for k, sym in {**S.FRESH_YH, **S.YH_CHECK}.items():
        adj = sym.endswith((".TW", ".TWO"))
        try:
            url = (f"https://query1.finance.yahoo.com/v8/finance/chart/{urllib.parse.quote(sym)}"
                   f"?period1=-500000000&period2={int(time.time())}&interval=1d&events=div%2Csplit")
            q = F.parse_yahoo(json.loads(F._get(url, timeout=60).decode("utf-8")), time.time(), adj=adj)
            if len(q) < 500:
                raise ValueError(f"只有 {len(q)} 筆")
            (OUT / f"{k}.json").write_text(json.dumps(q, separators=(",", ":"), sort_keys=True), encoding="utf-8")
            print(f"[cosmos] {k}（{sym}）{len(q)} 筆 {min(q)}～{max(q)}", flush=True)
        except Exception as e:                            # noqa: BLE001 —— 每個代號各自失敗
            bad += 1
            print(f"[cosmos] {k}（{sym}）✗ {type(e).__name__}: {str(e)[:160]}", flush=True)
        time.sleep(1)
    return 1 if bad == len(S.FRESH_YH) + len(S.YH_CHECK) else 0


if __name__ == "__main__":
    raise SystemExit(main())
