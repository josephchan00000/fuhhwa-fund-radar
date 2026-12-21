#!/usr/bin/env python3
"""08:58 用台指期即時價再估 09:01（時點 C；arm/lab/pm858.py；docs/lab_premarket_plan.md 第 18.1 節；.github/workflows/fut_preopen.yml 叫它）。

  --wait        （和 --fetch 一起用）等到 08:58:00（休市、或已經過了 09:00:30 就馬上結束）
  --fetch OUT   08:58:00 抓一次期交所 MIS 台指期報價，算 08:58 再估，寫到 OUT（不動 repo；沒算出來就不寫 OUT）
  --apply IN    把 IN 掛進 data/lab/premkt.json（只有那份是今天的才掛）、記到 data/lab/fut/e858.json、重建選擇權頁
  --stats ROOT  每晚：用資料分支 ROOT＋main 的逐筆算過去的日子 → data/lab/pm858_research.json（txo_data.yml 叫）
08:58 取樣（scripts/fut_preopen.py）同時在跑：這支只在背景問期交所、一次一個請求，不碰取樣的時點、批次、頻率。
要的是 08:58:00 以前最後一筆成交：回來的成交時間晚於 08:58:00 就不能用（再問只會更晚）→ 今天不出；09:00:30 還沒算出來就放棄。
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from arm import clock  # noqa: E402
from arm import fileio  # noqa: E402
from arm import twholidays as H  # noqa: E402
from arm.lab import pm858 as E  # noqa: E402

START = 8 * 3600 + 58 * 60             # 08:58:00 問
GIVE_UP = 9 * 3600 + 30                # 09:00:30 還沒算出來就放棄
STEP = 1


def log(*a) -> None:
    print("[08:58 再估]", *a, flush=True)


def now_s() -> float:
    n = clock.now_tw()
    return n.hour * 3600 + n.minute * 60 + n.second + n.microsecond / 1e6


def _read(p: Path):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def skip_today() -> str | None:
    d = clock.today_tw()
    if H.is_closed(d) is True:
        return f"{d} 休市"
    if now_s() > GIVE_UP:
        return f"已經 {clock.now_tw():%H:%M:%S}，過了 09:00:30"
    return None


def wait() -> int:
    why = skip_today()
    if why:
        log(why, "，不等")
        return 1
    w = START - now_s()
    if w > 0:
        log(f"等到 08:58:00（{w / 60:.1f} 分鐘）")
        time.sleep(w)
        while now_s() < START:                       # sleep 可能早醒幾毫秒
            time.sleep(0.01)
    return 0


def fetch(out: Path, get_tf=None) -> int:
    from arm.lab import futpre as P
    from arm.lab import premkt as PM
    get_tf = get_tf or P._get_tf
    why = skip_today()
    if why:
        log(why)
        return 0
    today = clock.today_tw().isoformat()
    pm = _read(PM.OUT)
    if not pm or pm.get("next") != today:
        log(f"盤前作戰圖不是今天的（{(pm or {}).get('next')}），不再估")
        return 0
    if (E.cur(pm) or {}).get("d") == today:
        log("今天已經再估過了")
        return 0
    research = _read(E.RES)
    if not E.ok_research(research) or not E.summary(E.ok_research(research), today):
        log("過去的日子不夠或研究檔不是這一版，不出數字")
        return 0
    if now_s() < START:
        log("還沒到 08:58:00，不問（要先 --wait）")
        return 0
    while now_s() < GIVE_UP:
        quotes, st = get_tf()
        hms = clock.now_tw().strftime("%H%M%S")
        if quotes:
            e = E.estimate(pm, quotes, research, hms, today)
            if e:
                fileio.write_text(out, json.dumps(e, ensure_ascii=False) + "\n")
                log(f"{e['sym']} {e['pt']} 成交 {e['px']:,.0f}（{e['ref_src']} {e['ref']:,.0f}），預估 09:01 約 {e['est']:,}"
                    f"（之前 {e['prev_t']} 估 {e['prev_est']:,}），八成在 ±{e['p80']}、平常差 ±{e['typ']}（過去 {e['n']} 天）")
                return 0
            from arm.lab.pm850 import pick
            q = pick(quotes, pm)
            if q and str(q.get("CTime") or "") > E.T_HMS:
                log(f"回來的成交時間已經是 {q.get('CTime')}（晚於 08:58:00），今天不出")
                return 0
            log(f"報價還不能用（{st}），1 秒後再問")
        else:
            log(f"沒抓到（{st}），1 秒後再問")
        time.sleep(STEP)
    log("到 09:00:30 還沒算出來，放棄")
    return 0


def apply(src: Path) -> int:
    from arm.lab import premkt as PM
    from arm.lab import txopage
    e = _read(src)
    pm = _read(PM.OUT)
    if not e or not pm:
        log("沒有再估或盤前作戰圖")
        return 0
    lg = _read(E.LOG) or {}
    if not E.apply(pm, e, lg):
        log(f"盤前作戰圖是 {pm.get('next')} 的、再估是 {e.get('d')} 的，不掛")
        return 0
    fileio.write_text(PM.OUT, json.dumps(pm, ensure_ascii=False, separators=(",", ":"), sort_keys=True) + "\n")
    fileio.write_text(E.LOG, json.dumps(lg, ensure_ascii=False, separators=(",", ":"), sort_keys=True) + "\n")
    log("選擇權頁", "已更新" if txopage.build() else "沒變")
    return 0


def stats(root: Path) -> int:
    out = E.research(root, log=log)
    txt = json.dumps(out, ensure_ascii=False, separators=(",", ":"), sort_keys=True) + "\n"
    old = E.RES.read_text(encoding="utf-8") if E.RES.exists() else ""
    if not out.get("rows") and old:
        log("算不出任何一天，研究檔照舊（不覆寫成空）")
        return 0
    if txt != old:
        fileio.write_text(E.RES, txt)
    st = E.summary(out["rows"], "9999-12-31")
    log(f"寫入 {E.RES.name}：{len(out['rows'])} 天" + (f"；八成範圍＝正常波動 × {st['p80_em']}、包住 {st['cover'][0]}／{st['cover'][1]}" if st else ""))
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--wait", action="store_true")
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--fetch", metavar="OUT")
    g.add_argument("--apply", metavar="IN")
    g.add_argument("--stats", metavar="ROOT")
    a = ap.parse_args()
    if a.wait and wait() != 0:
        return 0
    if a.fetch:
        return fetch(Path(a.fetch))
    if a.apply:
        return apply(Path(a.apply))
    if a.stats:
        return stats(Path(a.stats))
    if not a.wait:
        ap.error("要給 --wait／--fetch／--apply／--stats 其中一個")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
