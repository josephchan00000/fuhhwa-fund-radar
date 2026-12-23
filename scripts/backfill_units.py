#!/usr/bin/env python3
"""官方股數變動表補回 2013 年（只在 CI 跑：容器擋證交所、櫃買、公開資訊觀測站）。寫進每天在更新的同兩份檔，讀的人不必分新舊：

  ① units：減資、變更面額恢復買賣參考價（market.UNIT_SRC 四張表，一年一請求）→ data/lab/unitchg.json（平常 collect.update_units 只看最近 30 天）
  ② ann：公開資訊觀測站「股利分派公告彙總表」（一年一市場一請求）→ 上市「權」「權息」每一筆的配股、現金、認購 → data/lab/stkdiv.json；
     算出來的參考價要和證交所公布的對得上才收（差一檔升降單位加 0.3% 以內），對不上、沒有公告（已下市）的留給 ③
  ③ detail：剩下的逐筆抓證交所除權明細（TWT49UDetail，一筆一請求；證交所擋得兇，連續 5 筆抓不到就停、下一輪接著抓）
  ④ taiex：加權指數每天的開高低收（一個月一請求，約 168 請求）→ data/lab/twii.json；之後每天 v3data.update_tr_recent 接著補

用法：TZ=Asia/Taipei python3 scripts/backfill_units.py --only units|ann|detail|taiex [--years 2013-2026] [--budget-min 60]
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from arm import clock                                                     # noqa: E402
from arm.lab import market, store, trades, v3data                                 # noqa: E402

COOL = 60


def ask(url: str) -> dict | None:
    """一個請求，最多試三次；被擋就停久一點。"""
    for n in range(3):
        try:
            txt = market.get_bytes(url, retries=1, timeout=40, use_cache=False).decode("utf-8", "replace").strip()
            time.sleep(market.UA_SLEEP_TWSE)
            return json.loads(txt)
        except Exception as e:                                           # noqa: BLE001
            print(f"  ✗ 第 {n + 1} 次 {url[-90:]}：{str(e)[:90]}", flush=True)
            time.sleep(COOL * (n + 1))
    return None


def units(years: list[int]) -> None:
    today = clock.today_tw().isoformat()
    for k, (nm, url, sep) in enumerate(market.UNIT_SRC):
        for y in years:
            a, b = f"{y}-01-01", min(f"{y}-12-31", today)
            d = ask(url.format(a=a.replace("-", sep), b=b.replace("-", sep)))
            x = market.parse_units(d) if d else None
            if d and x is None and "沒有符合" in str(d.get("stat") or ""):
                x = []
            print(f"[官方] {nm} {y}：" + ("✗ 抓不到" if x is None else f"{len(x)} 筆"), flush=True)
            if x is None:
                continue
            doc = store.read_json("unitchg.json", {}) or {}
            keep = [r for r in doc.get("rows") or [] if not (r[4] == k and a <= r[0] <= b)]
            if not x and len(keep) < len(doc.get("rows") or []):
                print("  ✗ 整年變成沒有：沿用既有的", flush=True)
                continue
            store.write_json("unitchg.json", {**doc, "rows": sorted(keep + [[*r[:4], k, *r[4:]] for r in x if a <= r[0] <= b])})


def want(rows: list) -> list[list]:
    """上市「權」「權息」還沒有明細的除權息表列（日, 代號, 合計, 類型, 前收, 參考價, …），新的在前。"""
    have = {(r[0], r[1]) for r in rows}
    return sorted((r for _, x in store.load("divtw") for r in x.get("rows") or []
                   if r[3] != "息" and r[1].isdigit() and len(r[1]) == 4 and r[4] and r[5] and (r[0], r[1]) not in have), key=lambda r: r[0], reverse=True)


def match(ann: list[list], r: list) -> list[float] | None:
    """公告裡這一天的配股、現金、認購（各取最晚一次公告；同一天配股與增資分開公告）→ [每千股配股, 每股現金, 每千股認購, 認購價]；
    照它算出來的參考價和證交所的對不上＝None。"""
    d, b, ref = r[0], r[4], r[5]
    last = lambda f: max((x for x in ann if f(x)), key=lambda x: x[7] or "", default=None)          # noqa: E731
    s, h, q = last(lambda x: x[1] == d and x[2]), last(lambda x: x[3] == d and x[4]), last(lambda x: x[1] == d and x[5] and x[6])
    n, cash, m, p = (s[2] if s else 0.0), (h[4] if h else 0.0), (q[5] if q else 0.0), (q[6] if q else 0.0)
    if not (s or q):
        return None
    err = lambda m: abs((b - cash + m / 1000 * p) / (1 + n / 1000 + m / 1000) - ref)                # noqa: E731
    near = lambda m: err(m) <= max(1.01 * trades.tick(ref), 0.003 * ref)                            # noqa: E731
    if m and not near(m):                                                 # 認股比率是股東認的那一份，參考價用的是全部增資股數（多了員工與公開承銷）：配股、現金對得上，只有認購股數要放大
        big = (b - cash - (1 + n / 1000) * ref) / (ref - p) * 1000 if ref > p else 0.0
        return [n, cash, m, p] if m < big < 1.6 * m else None
    return [n, cash, m, p] if near(m) else None


def ann(years: list[int]) -> None:
    by: dict[str, list] = {}
    for y in years:
        got = {m: market.fetch_divann(y, m) for m in ("sii", "otc")}
        print(f"[股利公告] {y}：上市 {len(got['sii'] or [])}、上櫃 {len(got['otc'] or [])} 列", flush=True)
        for r in (got["sii"] or []) + (got["otc"] or []):
            by.setdefault(r[0], []).append(r)
    rows = [list(r) for r in (store.read_json("stkdiv.json", {}) or {}).get("rows") or []]
    n0, todo = len(rows), want(rows)
    for r in todo:
        if (x := match(by.get(r[1]) or [], r)):
            rows.append([r[0], r[1], *x])
    store.write_json("stkdiv.json", {"rows": sorted(rows)})
    print(f"[股利公告] 上市除權 {len(todo)} 筆，公告對得上 {len(rows) - n0} 筆", flush=True)


def detail(end: float) -> None:
    rows = [list(r) for r in (store.read_json("stkdiv.json", {}) or {}).get("rows") or []]
    todo, bad = want(rows), 0
    print(f"[明細] 還要 {len(todo)} 筆", flush=True)
    for n, (d, c, *_) in enumerate(todo):
        if time.time() > end or bad >= 5:
            break
        x = ask(f"https://www.twse.com.tw/rwd/zh/exRight/TWT49UDetail?STK_NO={c}&T1={market.ymd(d)}&response=json")
        p = market.parse_exright_detail(x) if x else None
        bad = 0 if x else bad + 1
        if p:
            rows.append([d, c, *p])
        elif x:
            print(f"[明細] {d} {c} 沒有明細：stat={x.get('stat')}", flush=True)
        if n % 50 == 49:
            store.write_json("stkdiv.json", {"rows": sorted(rows)})
    store.write_json("stkdiv.json", {"rows": sorted(rows)})
    print(f"[明細] 還差 {len(want(rows))} 筆", flush=True)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--budget-min", type=int, default=60)
    ap.add_argument("--only", choices=("units", "ann", "detail", "taiex"), required=True)
    ap.add_argument("--years", default="2013-2026")
    o = ap.parse_args()
    y0, _, y1 = o.years.partition("-")
    ys = list(range(int(y0), int(y1 or y0) + 1))
    if o.only == "units":
        units(ys)
    elif o.only == "ann":
        ann(ys)
    elif o.only == "taiex":
        end = time.time() + o.budget_min * 60
        print(f"[加權指數] 新增 {v3data.fill_index(ys[0], left=lambda: time.time() < end)} 天", flush=True)
    else:
        detail(time.time() + o.budget_min * 60)
