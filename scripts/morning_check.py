#!/usr/bin/env python3
"""06:35「全部更新」開場檢查（2026-12-31 起）：昨天盤後到清晨的資料齊不齊、準時鐘還在不在；有缺就當場補觸發。

05:08／07:52／15:33／21:47 四個 Routine 停用後，平日沒有人在班後回頭看：當天由準時鐘多跑一次補（scripts/ontime.py 16:20、22:50），
隔天早上由這一支總檢查一次。只讀 origin/main 與 GitHub 的執行紀錄，不抓資料。

  TZ=Asia/Taipei python3 scripts/morning_check.py          缺的會補觸發
  TZ=Asia/Taipei python3 scripts/morning_check.py --dry    只看
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

import ontime  # noqa: E402
from arm import clock, twholidays, usnews  # noqa: E402

AH, EH = "afterhours_refresh.yml", "etf_holdings.yml"


def last_tw(d: date) -> date:
    """d 之前（不含）最近一個台股交易日。"""
    d -= timedelta(days=1)
    while d.weekday() >= 5 or twholidays.is_closed(d):
        d -= timedelta(days=1)
    return d


def gaps(today: date, chips: dict, index: dict, etf: dict) -> list[tuple[str, str]]:
    """[(該補觸發的 workflow, 缺什麼)]"""
    S, tw, us, out = chips.get("series") or {}, last_tw(today), usnews._prev_us_trading_day(today - timedelta(days=1)), []
    for keys, d, what in ((("inst_total", "margin_bal"), tw, "台股"), (("sox", "tsm_adr", "vix"), us, "美股")):
        for k in keys:
            if d.isoformat() not in (S.get(k) or {}):
                out.append((AH, f"{what} {k} 沒有 {d:%m/%d}（最新 {max(S.get(k) or ['—'])}）"))
    nav = max(((f.get("nav_date") or "").replace("/", "-") for f in index.get("funds") or []), default="")
    if nav < last_tw(tw).isoformat():
        out.append((AH, f"基金淨值只到 {nav or '—'}"))
    h = ((etf.get("etfs") or {}).get("00991A") or {}).get("date") or ""
    if h < tw.isoformat():
        out.append((EH, f"00991A 持股只到 {h or '—'}"))
    return out


def _main_json(p: str) -> dict:
    r = subprocess.run(["git", "show", f"origin/main:{p}"], cwd=ROOT, capture_output=True, text=True)
    try:
        return json.loads(r.stdout)
    except ValueError:
        return {}


def main() -> int:
    dry, today = "--dry" in sys.argv, clock.today_tw()
    subprocess.run(["git", "fetch", "-q", "origin", "main"], cwd=ROOT, check=True)
    if "GITHUB_REPOSITORY" not in os.environ:
        url = subprocess.run(["git", "remote", "get-url", "origin"], cwd=ROOT, capture_output=True, text=True).stdout
        os.environ["GITHUB_REPOSITORY"] = "/".join(url.strip().removesuffix(".git").split("/")[-2:])
    miss = gaps(today, _main_json("data/macro_chips.json"), _main_json("data/funds/_index.json"), _main_json("data/etf_holdings.json"))
    for wf, t in miss:
        print(f"🔴 {t}")
    for wf in sorted({w for w, _ in miss}):
        if ontime.running(wf):
            print(f"   {wf} 正在跑，等它")
        else:
            print(f"   {wf} " + ("（--dry，沒觸發）" if dry else "已補觸發" if ontime.fire(wf) else "補觸發失敗"))
    if not miss:
        print("🟢 昨天盤後與清晨的資料都到齊")
    alert = _main_json("data/afterhours_alert.json")
    if alert.get("missing"):
        print(f"🔴 盤後警示 {alert.get('date')}：{'、'.join(alert['missing'])}")
    n = ontime.running("clock.yml")
    if n or dry:
        print(f"{'🟢 準時鐘接力中' if n else '🔴 準時鐘沒有人在接力'}（{n} 棒）")
    else:
        print("🔴 準時鐘斷了：" + ("已重新開始" if ontime.revive() == 0 else "重新開始失敗"))
    g = _main_json("data/holdings_intro_gap.json").get("items") or []
    print(f"{'🟠' if g else '🟢'} 持股簡介缺 {len(g)} 檔" + "".join(f"\n   {i.get('src')}｜{i.get('ticker') or ''}｜{i.get('name')}" for i in g))
    u = _main_json("data/etf_upcoming_gap.json").get("items") or []
    print(f"{'🟠' if u else '🟢'} 新 ETF 待登錄 {len(u)} 檔" + "".join(f"\n   {i.get('kind')}｜{i.get('code') or ''}｜{i.get('name')}" for i in u))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
