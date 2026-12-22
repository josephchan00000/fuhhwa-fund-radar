#!/usr/bin/env python3
"""2026-06 以前的股數變動（官方減資、面額變更表之前）→ data/lab/unit_old.json，給 arm/lab/epsunit.py 用。只跑一次，資料是固定的歷史。

兩個獨立來源對得上才算：
  ① 官方月底收盤 ÷ Yahoo 收盤（trades.Raw 的量測點）跳了一個倍數——Yahoo 會把配股、減資、改面額往前換算，現金增資不會；
  ② 月底發行股數（證交所、櫃買）在前一個月到後四個月之間變了同一個倍數。
沒有 Yahoo 長歷史的小公司：股數變一成五以上、月底股價跟著反向變（差不到三成五）、前後財報的「權益 ÷ 每股淨值」也變了同一個倍數才算
（股數變多的只認一拆二以上——配股加現金增資也會長這樣）。
順便列出「證交所的權列其實是現金增資」的（is_cash：用股數反推認購價）：那些不是配股，每股盈餘不換算。Yahoo 有一部分現增也往前換算，不能拿來判斷。

  TZ=Asia/Taipei python3 scripts/run_unit_old.py
"""
from __future__ import annotations

import bisect
import math
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from arm.lab import company, eqfacts, store, trades                     # noqa: E402

LAST = "2026-06-01"          # 之後有官方減資、面額變更表（unitchg.json）與配股明細（stkdiv.json）
MIN, TOL = 0.008, 0.006      # 倍數（取對數）小於 0.8% 不看；兩個來源差 0.6%（或倍數的一成二）以內算同一件


def add(ym: str, n: int) -> str:
    return eqfacts._add_months(ym, n)


def days(a: str, b: str) -> int:
    return (date.fromisoformat(b) - date.fromisoformat(a)).days


def near(a: float, b: float) -> bool:
    return abs(a - b) <= max(TOL, 0.12 * abs(b))


def shares_match(ms: dict, a: str, b: str, j: float) -> float | None:
    """a 月（或前一個月）→ b 月（到後四個月）的股數比，最接近 j 的那一個；對不上＝None。"""
    A = [ms[m][1] for m in (a, add(a, -1)) if ms.get(m) and ms[m][1]]
    B = [ms[m][1] for m in (add(b, n) for n in range(5)) if ms.get(m) and ms[m][1]]
    r = [math.log(x / y) for x in A for y in B]
    best = min(r, key=lambda x: abs(x - j), default=None)
    return best if best is not None and near(best, j) else None


def is_cash(ms: dict, b: dict, ex: str, k: float, flat: bool = False) -> bool:
    """證交所的「權」列是配股還是現金增資。配股：股數剛好多了參考價那個倍數。現金增資：參考價 ＝（前收＋認購價 × 增資比）÷（1＋增資比），
    用股數反推的認購價在前收的一半以上（2013～2026：六成到九成五的 475 件、不到一半的 24 件＝配股加別的，兩群分得很開）；
    中間的（兩成五到一半）再看 Yahoo：除權前後的倍數沒跳（flat）＝現金增資（銘旺科 2024-07，認購價約市價一半）。"""
    j, m = math.log(k), ex[:7]
    A = next((ms[x][1] for x in (add(m, -1), add(m, -2)) if ms.get(x) and ms[x][1]), None)
    B = [ms[x][1] for x in (add(m, n) for n in range(5)) if ms.get(x) and ms[x][1]]
    if not A or not B:
        return False
    tol = max(0.002, 0.05 * abs(j))
    if min(abs(math.log(A / x) - j) for x in B) <= tol or (abs(j) > 0.02 and book_match(b, ex, j, tol)):
        return False                                                       # 財報的股數剛好多了那個倍數（同一個月還有換股併購的：永豐金 2025-08）
    r = max(B) / A - 1
    if r > max(0.003, (1 / k - 1) * 1.02):
        s = ((1 + r) * k - 1) / r
        return s >= 0.5 or (flat and s >= 0.25)
    return max(B) / A < 1.001                                              # 四個月後股數還是一樣：不是配股


def plain(r: float) -> bool:
    """股數比剛好是「每股配幾分」的整數（半分一格）：沒有摻到別的增資，直接用；不是的（鴻海 2013-09 同一個月還有員工分紅配股）用 Yahoo 的倍數。"""
    n = (math.exp(-r) - 1) * 200
    return abs(n - round(n)) < 0.004


def halt_end(t: list[str], cal: list[str], a: str, b: str) -> str:
    """(a, b] 之間停牌最久的那一段之後，第一個有成交的日子；沒有停牌＝中間那天。"""
    ds = [d for d in cal if a < d <= b]
    have, run, best = set(t), 0, (0, None)
    for d in ds:
        if d in have:
            if run > best[0]:
                best = (run, d)
            run = 0
        else:
            run += 1
    return best[1] if best[0] >= 3 else ds[len(ds) // 2]


def book_shares() -> dict[str, dict[str, float]]:
    """{代號: {季底: 權益 ÷ 每股淨值}}。"""
    out: dict[str, dict] = {}
    for key, doc in store.load("fsq"):
        for m in ("sii", "otc"):
            for c, x in (doc.get(f"bs_{m}") or {}).items():
                e = x.get("eqp") if x.get("eqp") is not None else x.get("eq")
                if e and x.get("bvps") and abs(x["bvps"]) >= 1:
                    out.setdefault(c, {})[f"{key[:4]}-{('03-31', '06-30', '09-30', '12-31')[int(key[5]) - 1]}"] = e / x["bvps"]
    return out


def book_match(b: dict, d: str, r: float, tol: float = 0.0) -> bool:
    qs = sorted(b)
    x, y = [q for q in qs if q < d][-2:], [q for q in qs if q >= d][:3]
    return any(b[i] * b[k] > 0 and (abs(math.log(b[i] / b[k]) - r) <= tol if tol else near(math.log(b[i] / b[k]), r)) for i in x for k in y)


def month_k(R, c: str, doc: dict) -> tuple[list[str], list[float]]:
    """每月底的 官方收盤 ÷ Yahoo 收盤。不用除權前一天的點：現金增資時 Yahoo 只換算除權前幾天，那一點會假跳。單獨一個月不一樣的當雜訊拿掉。"""
    p = [(d, px / doc["c"][i]) for d, px in sorted(R.me.get(c) or []) if (i := doc["_ix"].get(d)) is not None and doc["c"][i]]
    keep = [x for n, x in enumerate(p) if not (0 < n < len(p) - 1 and abs(p[n - 1][1] / p[n + 1][1] - 1) <= 0.004 < abs(x[1] / p[n + 1][1] - 1))]
    return [d for d, _ in keep], [k for _, k in keep]


def main() -> int:
    R, mp, bk = trades.Raw(), company.month_px(), book_shares()
    cal = (store.read("v3px", "TWII") or {}).get("t") or []
    rows, cash, miss = [], [], []
    twse = {c: {r[0] for r in v} for c, v in eqfacts._ex_tables()[0].items()}
    for c in sorted(mp):
        ms = mp[c]
        known = {d: 1 / x if x else None for d, x, _ in eqfacts.stock_events(c, raw=True) if d < LAST}
        doc = R.doc(c)
        ds, ks = month_k(R, c, doc) if doc and doc.get("t") else ([], [])

        def flat(ex: str, k: float) -> bool:
            i = bisect.bisect_left(ds, ex)
            return doc["src"] == "yahoo" and 0 < i < len(ds) and all(abs(math.log(ks[i] / x)) < 0.2 * abs(math.log(k)) for x in ks[max(i - 2, 0):i])
        bad = {d for d in known if d in twse.get(c, ()) and known[d] and is_cash(ms, bk.get(c) or {}, d, known[d], bool(ds) and flat(d, known[d]))}
        cash += [[d, c] for d in bad]
        miss += [[d, c, round(k, 6)] for d, k in known.items() if k and ds and d not in bad and abs(math.log(k)) > MIN and flat(d, k)]
        miss += [[d, c, k] for d, k in (doc or {}).get("fx") or []]        # 已經改過的（fix_yahoo_stk.py）留著紀錄
        if doc and doc.get("t"):
            new = []
            for (d0, k0), (d1, k1) in zip(zip(ds, ks), zip(ds[1:], ks[1:])):
                j = math.log(k1 / k0)
                if abs(j) < MIN or d1 >= LAST:
                    continue
                inn = [(d, k) for d, k in known.items() if d0 < d <= d1]
                got = sum(math.log(k) for d, k in inn if k and d not in bad)
                if near(got, j):
                    continue
                r = shares_match(ms, d0[:7], d1[:7], j)
                if r is None:
                    continue
                kind = "cut" if r > 0 else "stk" if inn or r > -0.6 else "par"
                inn = inn if r < 0 else []                                 # 減資那個月剛好也有現金增資（泰福-KY 2023-03）
                d = inn[0][0] if inn else halt_end(doc["t"], cal, d0, d1)
                if not inn and any(k and x not in bad and near(math.log(k), j) and abs(days(x, d)) <= 75 for x, k in known.items()):
                    continue                                               # 同一件配股，Yahoo 換算的月份差一個月
                new.append([d, c, round(math.exp(r if kind == "cut" or abs(r - j) < 0.004 or plain(r) else j), 6), kind, "yahoo"])
            for a, b in zip(new, new[1:]):                                 # 股數只變一次、倍數跳兩次（分在兩個月）→ 留有除權日的那一件
                if days(a[0], b[0]) <= 120 and near(math.log(a[2]), math.log(b[2])) and shares_match(ms, a[0][:7], b[0][:7], math.log(a[2] * b[2])) is None:
                    (a if b[0] in known else b)[2] = None
            both = {x[0] for x in new if x[2] and x[0] in bad and plain(math.log(x[2]))}      # 同一天配股又現增（虹冠電 2013-08）：配股那一半算
            cash = [x for x in cash if x[1] != c or x[0] not in both]
            rows += [x for x in new if x[2] and (x[0] not in bad or x[0] in both)]
        else:
            ys = [m for m in sorted(ms) if m < LAST[:7]]
            for a, b in zip(ys, ys[1:]):
                (p0, s0), (p1, s1) = ms[a], ms[b]
                if not s0 or not s1 or -0.6 < (r := math.log(s0 / s1)) < 0.15:
                    continue
                if any(k and a <= d[:7] <= b and near(math.log(k), r) for d, k in known.items()):
                    continue
                if abs(math.log(p1 / p0) - r) < 0.35 * abs(r):
                    mid = [d for d in cal if a < d[:7] <= b]
                    if not book_match(bk.get(c) or {}, mid[len(mid) // 2], r):
                        continue
                    rows.append([mid[len(mid) // 2], c, round(math.exp(r), 6), "par" if r < 0 else "cut", "month"])
    doc = {"src": "證交所、櫃買月底收盤與發行股數 × Yahoo 日線（到 2026-10-14）", "until": LAST, "rows": sorted(rows), "cash": sorted(cash), "miss": sorted(miss)}
    store.write_json("unit_old.json", doc)
    print("真的配股、Yahoo 沒往前換算：", sorted(miss))
    print(f"股數變動 {len(rows)} 件（{len({r[1] for r in rows})} 家）、其實是現金增資的權列 {len(cash)} 件")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
