#!/usr/bin/env python3
"""準時鐘：時間到了就用指令觸發別的 workflow（.github/workflows/clock.yml；wiki/ops/schedule.md）。

GitHub 的定時（cron）2026-12 量到遲 4～9 小時，用指令觸發（dispatch）卻是幾秒就開跑。所以讓一支流程自己接力：
每一棒先在環境 clock 的「等待計時器」等 HOP 分鐘（官方：等待不佔機器、不計費），醒來看接下來 HOP 分鐘內有沒有該觸發的班——
有就等到那一分鐘觸發，然後叫下一棒。睡過頭（醒來已經過了時間）就馬上補觸發，最多補 LATE 分鐘內的。

防呆：計時器沒設好時，下一棒會立刻開跑、變成無限連跑 → 這一棒從建立到開始不到 HOP-5 分鐘就停在這裡、不叫下一棒。

  python3 scripts/ontime.py tick --last 2026-12-28T07:40+08:00   （CI 用；--dry 只印不觸發）
  python3 scripts/ontime.py revive                               （CI 的 cron 用：沒有人在接力就重新開始）
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
from datetime import datetime, timedelta, timezone

TW = timezone(timedelta(hours=8))
HOP = 30                       # 分；要和 GitHub 環境 clock 的等待計時器一樣
LATE = 120                     # 分；睡過頭多久以內還補觸發
WD = {1, 2, 3, 4, 5}
SLOTS = [                      # 台北時間、星期（1＝週一）、要觸發的 workflow
    ("05:08", {2, 3, 4, 5}, ("etf_holdings.yml",)),
    ("05:32", {2, 3, 4, 5}, ("afterhours_refresh.yml",)),    # VIX 冬天 05:15 才收盤、報價又延遲 15 分鐘；05:08 抓的話那天的 VIX 一定缺
    ("07:52", WD, ("fut_preopen.yml",)),
    ("15:33", WD, ("afterhours_refresh.yml",)),
    ("21:47", WD, ("afterhours_refresh.yml", "etf_holdings.yml")),
]


def due(last: datetime, now: datetime, slots=SLOTS) -> list[tuple[datetime, tuple[str, ...]]]:
    """(last, now+HOP+2 分] 之間的班，時間早的在前；過了 LATE 分鐘的不補。"""
    last, now = last.astimezone(TW), now.astimezone(TW)
    lo, hi, out = max(last, now - timedelta(minutes=LATE)), now + timedelta(minutes=HOP + 2), []
    d = lo.date()
    while d <= hi.date():
        for hm, days, wf in slots:
            t = datetime(d.year, d.month, d.day, int(hm[:2]), int(hm[3:]), tzinfo=TW)
            if d.isoweekday() in days and lo < t <= hi:
                out.append((t, wf))
        d += timedelta(days=1)
    return sorted(out, key=lambda x: x[0])


def _api(*a: str) -> str:
    return subprocess.run(["gh", "api", *a], check=True, capture_output=True, text=True).stdout


def _wf(name: str) -> str:
    return f"repos/{os.environ['GITHUB_REPOSITORY']}/actions/workflows/{name}"


def fire(name: str, *extra: str) -> bool:
    for i in range(5):
        try:
            _api("-X", "POST", _wf(name) + "/dispatches", "-f", "ref=main", *extra)
            return True
        except subprocess.CalledProcessError as e:
            print(f"  ⚠ 觸發 {name} 第 {i + 1} 次失敗：{(e.stderr or '').strip()[:160]}", flush=True)
            time.sleep(5 * (i + 1))
    return False


def waited_min() -> float:
    run = json.loads(_api(f"repos/{os.environ['GITHUB_REPOSITORY']}/actions/runs/{os.environ['GITHUB_RUN_ID']}"))
    t = datetime.fromisoformat(run["created_at"].replace("Z", "+00:00"))
    return (datetime.now(timezone.utc) - t).total_seconds() / 60


def tick(last: str, dry: bool = False) -> int:
    now = datetime.now(TW)
    if not dry and waited_min() < HOP - 5:
        print("::error::環境 clock 的等待計時器沒有設（或設太短）——這一棒停在這裡，不叫下一棒，免得無限連跑")
        return 1
    mark = datetime.fromisoformat(last) if last else now
    bad = 0
    for t, wfs in due(mark, now):
        s = (t - datetime.now(TW)).total_seconds()
        if s > 0 and not dry:
            print(f"等到 {t:%H:%M}（{s / 60:.0f} 分鐘）", flush=True)
            time.sleep(s)
        for w in wfs:
            ok = dry or fire(w)
            bad += not ok
            print(f"{'✓' if ok else '✗'} {t:%m/%d %H:%M} 的 {w}，實際 {datetime.now(TW):%H:%M:%S}", flush=True)
        mark = t
    mark = max(mark, now)
    if not dry and not fire("clock.yml", "-f", f"inputs[last]={mark.isoformat(timespec='seconds')}"):
        print("::error::下一棒叫不起來——等 clock.yml 自己的 cron 重新開始")
        bad += 1
    return 1 if bad else 0


def revive() -> int:
    n = 0
    for s in ("waiting", "queued", "pending", "in_progress"):
        n += json.loads(_api(f"{_wf('clock.yml')}/runs?event=workflow_dispatch&status={s}&per_page=1"))["total_count"]
    if n:
        print(f"接力還在（{n} 棒），不用管")
        return 0
    print("沒有人在接力——重新開始")
    return 0 if fire("clock.yml") else 1


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=("tick", "revive"))
    ap.add_argument("--last", default="")
    ap.add_argument("--dry", action="store_true")
    a = ap.parse_args()
    return revive() if a.cmd == "revive" else tick(a.last, a.dry)


if __name__ == "__main__":
    sys.exit(main())
