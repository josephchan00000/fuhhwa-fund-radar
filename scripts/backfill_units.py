#!/usr/bin/env python3
"""官方的減資、變更面額、除權明細補回 2013 年（只在 CI 跑：.ping/lab 第一行 unitfill；容器擋資料來源站）。

  ① 減資、變更面額恢復買賣參考價（market.UNIT_SRC 四張表，一年一請求）→ data/lab/unit_hist.json
     {"rows": [[恢復買賣日, 代號, 停牌前收盤, 參考價, 第幾張表, 減資原因]], "got": {"表-年": 筆數}}
  ② 上市「權」「權息」的除權明細（TWT49UDetail，一檔一天一請求）→ data/lab/stkdiv_hist.json
     {"rows": [[除權日, 代號, 每千股無償配股, 每股現金股利, 股東每千股認購, 認購價]], "none": [[除權日, 代號]]}
2026-06 以後的由每天的班次抓（collect.update_units、update_stkdiv），這裡只補以前的固定歷史，做完就不用再跑；
可以重跑：有的跳過，沒抓完的下次接著抓（none＝問了三次都沒有明細的）。

  python3 scripts/backfill_units.py [--budget-min 300] [--only units|detail|mops]
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from arm.lab import market, store                                        # noqa: E402

FROM, TO = 2013, "2026-05-31"
COOL = 60                    # 被擋（回擋頁）之後停幾秒再試


def ask(url: str, sleep: float) -> dict | None:
    """一個請求，最多試三次；被擋就停一分鐘。"""
    for n in range(3):
        try:
            txt = market.get_bytes(url, retries=1, timeout=40, use_cache=False).decode("utf-8", "replace").strip()
            time.sleep(sleep)
            return json.loads(txt)
        except Exception as e:                                           # noqa: BLE001
            print(f"  ✗ 第 {n + 1} 次 {url[-90:]}：{str(e)[:90]}", flush=True)
            time.sleep(COOL * (n + 1))
    return None


def units() -> None:
    doc = store.read_json("unit_hist.json", {}) or {}
    rows, got = [list(r) for r in doc.get("rows") or []], dict(doc.get("got") or {})
    for k, (nm, url, sep) in enumerate(market.UNIT_SRC):
        for y in range(FROM, int(TO[:4]) + 1):
            if f"{k}-{y}" in got:
                continue
            a, b = f"{y}-01-01", min(f"{y}-12-31", TO)
            d = ask(url.format(a=a.replace("-", sep), b=b.replace("-", sep)), market.UA_SLEEP_TWSE)
            if d is None:
                continue
            tab = d if d.get("fields") else next((t for t in d.get("tables") or [] if t.get("fields")), None)
            x = market.parse_units(d, why=True)
            if x is None and not tab and ("沒有符合" in str(d.get("stat") or "") or d.get("tables") is not None):
                x = []
            if x is None:
                print(f"[官方] {nm} {y} 看不懂：stat={d.get('stat')} 欄={(tab or {}).get('fields')}", flush=True)
                continue
            x = [r for r in x if a <= r[0] <= b]
            if y == FROM or not x:
                print(f"[官方] {nm} {y} 欄＝{(tab or {}).get('fields')}；第一列＝{((tab or {}).get('data') or [None])[0]}", flush=True)
            rows += [[*r[:4], k, r[4]] for r in x]
            got[f"{k}-{y}"] = len(x)
            print(f"[官方] {nm} {y}：{len(x)} 筆", flush=True)
            store.write_json("unit_hist.json", {"rows": sorted(rows), "got": got})


def probe_mops() -> None:
    """試公開資訊觀測站「除權息公告」彙總表（t108sb27，一年一張）：只印表頭與樣本列，不寫檔。"""
    import re
    from arm.http import post_bytes
    for mk, extra in (("sii", {}), ("sii", {"month": "", "b_date": "", "e_date": "", "type": "1"}), ("otc", {})):
        t0 = time.time()
        try:
            b = post_bytes("https://mopsov.twse.com.tw/mops/web/ajax_t108sb27",
                           {"encodeURIComponent": 1, "step": 1, "firstin": 1, "off": 1, "TYPEK": mk, "year": 107, **extra}, retries=1, timeout=240)
        except Exception as e:                                           # noqa: BLE001
            print(f"[試] {mk} {extra} ✗ {time.time() - t0:.0f}s {str(e)[:150]}", flush=True)
            continue
        h = market._decode(b)
        rows = [[re.sub(r"<[^>]+>", "", c).replace("&nbsp;", "").strip() for c in re.findall(r"<t[dh][^>]*>(.*?)</t[dh]>", tr, re.S | re.I)]
                for tr in re.findall(r"<tr[^>]*>(.*?)</tr>", h, re.S | re.I)]
        rows = [r for r in rows if r]
        print(f"[試] {mk} {extra}：{len(b)}B {time.time() - t0:.0f}s 列 {len(rows)}；開頭 {re.sub(r'<[^>]+>', ' ', h[:900]).split()[:25]}", flush=True)
        for r in rows[:4] + [r for r in rows if r and r[0] in ("2603", "1809", "4162", "6446", "2327")][:6]:
            print("   ", r, flush=True)
        time.sleep(5)


def detail(end: float) -> None:
    doc = store.read_json("stkdiv_hist.json", {}) or {}
    rows, none = [list(r) for r in doc.get("rows") or []], [list(r) for r in doc.get("none") or []]
    have = {(r[0], r[1]) for r in rows + none}
    want = sorted({(r[0], r[1]) for _, x in store.load("divtw") for r in x.get("rows") or []
                   if r[0] <= TO and r[3] != "息" and r[1].isdigit() and len(r[1]) == 4 and (r[0], r[1]) not in have}, reverse=True)
    print(f"[明細] 還要 {len(want)} 筆", flush=True)
    bad = 0
    for n, (d, c) in enumerate(want):
        if time.time() > end or bad >= 5:
            break
        x = ask(f"https://www.twse.com.tw/rwd/zh/exRight/TWT49UDetail?STK_NO={c}&T1={market.ymd(d)}&response=json", market.UA_SLEEP_TWSE)
        p = market.parse_exright_detail(x) if x else None
        if x is None:
            bad += 1
            continue
        bad = 0
        if p is None:
            print(f"[明細] {d} {c} 沒有明細：stat={x.get('stat')} 欄={x.get('fields')}", flush=True)
            none.append([d, c])
        else:
            rows.append([d, c, *p])
        if n < 5 or n % 100 == 0:
            print(f"[明細] {n} {d} {c} → {p}", flush=True)
        if n % 50 == 49:
            store.write_json("stkdiv_hist.json", {"rows": sorted(rows), "none": sorted(none)})
    store.write_json("stkdiv_hist.json", {"rows": sorted(rows), "none": sorted(none)})
    print(f"[明細] 有 {len(rows)} 筆、沒有明細 {len(none)} 筆、還差 {len(want) - len(rows) - len(none) + len(have)} 筆", flush=True)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--budget-min", type=int, default=300)
    ap.add_argument("--only", choices=("units", "detail", "mops"))
    o = ap.parse_args()
    t0 = time.time()
    if o.only == "mops":
        probe_mops()
    if o.only in (None, "units"):
        units()
    if o.only in (None, "detail"):
        detail(t0 + o.budget_min * 60)
