#!/usr/bin/env python3
"""宇宙策略（docs/lab_cosmos_plan.md）要的外部日線：七個從沒看過的市場（cosmospec.FRESH_YH）＋對照用的期貨與正 2 ETF（YH_CHECK）。

只在 CI 跑（lab_backfill.yml 的 cosmos 模式）；Yahoo 日線 → data/lab/cosmos/{代號}.json，{日期: 收盤}；ETF 用含息還原價。
抓一次就好，研究重跑才需要再抓；抓不到的保留舊檔、印出原因。
--daily（txo_data.yml 每天）：只抓紙上成績要的黃金最近一個月，補進舊檔沒有的日子，舊的不改；美東今天還沒過完的那一筆不收。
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


def daily(k: str = "gold") -> int:
    from arm import clock, fileio
    from arm.lab import cosmoslivespec as L
    p, sym, now = OUT / f"{k}.json", S.FRESH_YH[k], int(time.time())
    old = json.loads(p.read_text(encoding="utf-8"))
    url = f"https://query1.finance.yahoo.com/v8/finance/chart/{urllib.parse.quote(sym)}?period1={now - 31 * 86400}&period2={now}&interval=1d"
    try:
        q = F.parse_yahoo(json.loads(F._get(url, timeout=30).decode("utf-8")), time.time())
    except Exception as e:                                # noqa: BLE001
        print(f"[cosmos] {k} ✗ {type(e).__name__}: {str(e)[:160]}（沿用到 {max(old)}）", flush=True)
        return 1
    end = L.last_done(clock.now_tw())
    new = {d: v for d, v in q.items() if d not in old and max(old) < d <= end}
    if new:
        fileio.write_text(p, json.dumps({**old, **new}, separators=(",", ":"), sort_keys=True))
    print(f"[cosmos] {k} 補 {len(new)} 天：{new}（到 {max({**old, **new})}）", flush=True)
    return 0


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    if "--daily" in sys.argv:
        return daily()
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
