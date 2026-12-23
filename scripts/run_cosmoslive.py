#!/usr/bin/env python3
"""宇宙策略「疊在台股計畫上」的紙上成績（arm/lab/cosmoslive.py；docs/lab_cosmos_plan.md 第 7 節）→ data/lab/cosmos_live.json（只增不改）。

  python3 scripts/run_cosmoslive.py            # 不連網；黃金收盤先由 scripts/backfill_cosmos.py --daily 抓（只在 CI）
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from arm import clock, fileio                             # noqa: E402
from arm.lab import cosmos as C, cosmoslive as L, tilt as TL  # noqa: E402

RES = ROOT / "data" / "lab" / "cosmos_research.json"


def main(out: Path = L.LIVE) -> int:
    try:
        led = json.loads(out.read_text(encoding="utf-8"))
        led["days"]
    except (OSError, ValueError, KeyError, TypeError):    # 檔案不見也停：空的一本已經在 repo 裡，不見＝合併時弄丟，不能拿今天的資料重補一本
        print(f"[宇宙紙上成績] {out} 讀不到，不重開一本（只增不改；要重開先問使用者）", flush=True)
        return 1
    old = json.dumps(led.get("days") or {}, sort_keys=True)
    keep = set(led.get("days") or {})
    D = TL.load_carry()
    W = L.world({a: C.asset(a, D) for a in L.AS}, L.last_done(clock.now_tw()))
    L.update(led, W, clock.today_tw().isoformat())
    if json.dumps({d: v for d, v in led["days"].items() if d in keep}, sort_keys=True) != old:
        print("[宇宙紙上成績] 舊的日子被改了，不寫", flush=True)
        return 1
    bt = (json.loads(RES.read_text(encoding="utf-8")) if RES.exists() else {}).get("stack")
    try:
        plan = L.plan_ret()
    except Exception as e:                                # noqa: BLE001 —— 計畫那一段算不出來不擋疊加自己的紀錄
        plan = {}
        print(f"[宇宙紙上成績] 台股計畫的淨值沒算出來：{type(e).__name__} {str(e)[:120]}", flush=True)
    s = L.summarize(led, W, plan, bt)
    txt = json.dumps(led, ensure_ascii=False, separators=(",", ":"), sort_keys=True) + "\n"
    if not (out.exists() and out.read_text(encoding="utf-8") == txt):
        fileio.write_text(out, txt)
    print(f"[宇宙紙上成績] {s}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
