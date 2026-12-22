"""回測 v3 長歷史面板（docs/backtest_v3_plan.md 第 10 節）：把 v3px／v3me／除權息組成 bt3 引擎用的面板。

口徑：
  · 價格＝還原權息（含息總報酬）。Yahoo 來源：o／h／l／c 已還原股票股利，乘上「還原收盤 ÷ 收盤」補現金股利；
    FinMind（已下市）原始價：除權息表「參考價 ÷ 前收」由新往舊累乘（現金與配股都在內）。最後再做口徑連續化
    （相鄰兩日收盤比 >1.8 倍＝面額變更）。這個口徑下除權息日的漲停判斷剛好以參考價為基準（同交易所規則）。
  · 市值＝最近一個月底（含當天）的官方收盤 × 發行股數；20 日均成交值＝收盤 × 成交量（Yahoo，對還原不敏感）
    或成交金額（FinMind）。
  · 名單＝當天有價、有月底市值的股票，含之後下市者（下市後沒有價格，自然退出）。
"""
from __future__ import annotations

import bisect

from . import packtest as PT
from . import store
from .v3data import stock


def events() -> dict[str, list[tuple]]:
    """除權息事件 {代號: [(除權息日, 參考價 ÷ 前收, 現金部分倍數或 None)]}。
    上市 divtw：只有「息」知道現金部分（＝整體倍數），「權」「權息」的現金金額表上沒有 → None；
    上櫃 v3div：現金股利與配股分列 → 現金部分＝1 − 現金股利 ÷ 前收；只有配股＝1；
    兩欄都空白（2013～2026 共 505 筆，前收與參考價有差）→ None（現金部分不知道，用 Yahoo 還原收盤隱含的倍數）。
    2026-10-15 修正（逐筆交易核對時發現，docs/lab_trades_plan.md 第 9 節）：原本兩欄空白當成「沒有現金股利」，股利沒算進報酬。"""
    ev: dict[str, list] = {}
    for _, doc in store.load("divtw"):
        for r in doc.get("rows") or []:
            d, c, typ, before, ref = r[0], r[1], r[3], r[4], r[5]
            if before and ref and 0 < ref < before:
                ev.setdefault(c, []).append((d, ref / before, ref / before if typ == "息" else None))
    for _, doc in store.load("v3div"):
        for r in doc.get("rows") or []:
            d, c, before, ref, cash = r[0], r[1], r[2], r[3], r[4]
            if before and ref and 0 < ref < before:
                stk = r[5] if len(r) > 5 else None
                fc = 1 - cash / before if cash and 0 < cash < before else (1.0 if stk else None)
                ev.setdefault(c, []).append((d, ref / before, fc))
    return {c: sorted(set(v), key=lambda x: (x[0], x[1])) for c, v in ev.items()}


@store.memo("v3me_tw", "v3me_tp")
def month_end_caps() -> list[tuple[str, dict]]:
    """[(月底日, {代號: 市值})]，上市＋上櫃同月合併，依日期排序。"""
    by: dict[str, tuple[str, dict]] = {}
    for kind in ("v3me_tw", "v3me_tp"):
        for ym, doc in store.load(kind):
            d0, m0 = by.get(ym, ("", {}))
            caps = {c: px * sh for c, (px, sh) in (doc.get("s") or {}).items() if px and sh}
            by[ym] = (max(d0, doc.get("d") or ""), {**m0, **caps})
    return sorted(by.values())


def factor_yahoo(cal: list[str], c: list, a: list, ev: list[tuple]) -> list[float]:
    """Yahoo 價（已還原股票股利）的現金股利還原倍數：官方知道現金部分的用官方（純現金股利、上櫃全部），
    上市「權」「權息」用 Yahoo 還原收盤在當天隱含的倍數。2026-10-15 比對 1.1 萬筆現金股利：Yahoo 與官方差 >1%
    的約 2.5%（金額不同 119、沒扣 39、扣在別天 28），所以以官方為主。
    除權息日剛好休市（颱風假，例 2024-07-24／25；共 190 筆）→ 算在下一個交易日（2026-10-15 修正：原本整筆略過）。"""
    T = len(cal)

    def yf(i):
        if 0 < i < T and c[i - 1] and a[i - 1] and c[i] and a[i]:
            return (a[i - 1] / c[i - 1]) / (a[i] / c[i])
        return 1.0
    fs = []
    for d, _, fc in ev:
        i = bisect.bisect_left(cal, d)                    # 除權息日或之後的第一個交易日
        if i >= T or (i > 0 and cal[i] != d and _days(d, cal[i]) > 10):
            continue
        fs.append((cal[i], fc if fc is not None else yf(i)))
    return factor_events(cal, fs)


def _days(a: str, b: str) -> int:
    from datetime import date
    return (date.fromisoformat(b) - date.fromisoformat(a)).days


def factor_events(cal: list[str], ev: list[tuple[str, float]]) -> list[float]:
    """原始價的還原倍數：F[i]＝所有除權息日 > cal[i] 的「參考價 ÷ 前收」連乘。"""
    T = len(cal)
    F = [1.0] * T
    f, k = 1.0, len(ev) - 1
    for i in range(T - 1, -1, -1):
        while k >= 0 and ev[k][0] > cal[i]:
            f *= ev[k][1]
            k -= 1
        F[i] = f
    return F


def _yh_cash(c: str, ev: list[tuple]) -> list[tuple]:
    """Yahoo 價的日子要乘的倍數：配股、分割 Yahoo 已經還原過，只剩現金那一半（同 factor_yahoo）。官方表沒寫現金多少的
    （上市「權」「權息」）用長歷史分片的 Yahoo 還原收盤在當天隱含的倍數；連那個都沒有＝當作沒有現金股利。"""
    if all(fc is not None for _, _, fc in ev):
        return [(d, fc) for d, _, fc in ev]
    doc = store.read("v3px", c) or {}
    t, x, a = doc.get("t") or [], doc.get("c") or [], (doc.get("a") if doc.get("src") == "yahoo" else None) or []
    out = []
    for d, _, fc in ev:
        i = bisect.bisect_left(t, d)
        if fc is None and 0 < i < len(a) and all((x[i - 1], a[i - 1], x[i], a[i])):
            fc = (a[i - 1] / x[i - 1]) / (a[i] / x[i])
        out.append((d, 1.0 if fc is None else fc))
    return out


def _yh_days(P, c: str) -> list[bool]:
    """每一天用的是不是 Yahoo 價：官方分片沒有那天才用 Yahoo（analyze.Data.quote 同一個順序）。"""
    D = getattr(P, "D", None)
    q = (getattr(D, "yh", None) or {}).get(c) or {}
    mk = getattr(D, "mkt", None) or {}
    off = lambda d: any((((mk.get(d) or {}).get(k) or {}).get(c) or [None] * 4)[3] for k in ("q_tw", "q_tp"))   # noqa: E731
    return [d in q and not off(d) for d in P.cal]


JUMP = 0.11                          # 台股一天最多漲跌 10%：超過就不是真的漲跌
HALT = 4                             # 減資、換股面額一定先停牌：中間至少少這麼多個交易日


def _unit_jumps(h: list, l: list, c: list, yd: list[bool], offd: list[bool] | None = None) -> list[float] | None:
    """備援：官方減資、變更面額表（packtest.units，Px 已經先換算）沒有的，停牌後第一天、官方價與 Yahoo 價交接的那天，
    除權息都算進去之後還跳超過漲跌停＝股數單位變了，不是漲跌（興櫃轉上市、表還沒抓到）→ 更早的價格換到新的單位，
    參考價用「漲跌停 ±10% 裝得下當天最高、最低價」的範圍中點估。沒有這種日子＝None。
    offd＝那天官方收盤（上市、上櫃）都有：只有這種日子沒有價格才算停牌，官方檔缺幾天不算。"""
    G, hit, g, later = [1.0] * len(c), False, 1.0, None
    for i in range(len(c) - 1, -1, -1):
        if c[i] is None:
            G[i] = g
            continue
        halt = later is not None and (later - i if offd is None else 1 + sum(offd[i + 1:later])) >= HALT
        if later is not None and abs(c[later] / c[i] - 1) > JUMP and (halt or yd[i] != yd[later]):
            hi, lo = h[later] or c[later], l[later] or c[later]
            g *= (hi / 1.1 + lo / 0.9) / 2 / c[i]
            hit = True
        G[i], later = g, i
    return G if hit else None


def _official(P) -> list[bool]:
    mk = getattr(getattr(P, "D", None), "mkt", None) or {}
    return [bool((mk.get(d) or {}).get("q_tw") and (mk.get(d) or {}).get("q_tp")) for d in P.cal]


def tr_series(P, c: str, ev: list[tuple], offd: list[bool] | None = None) -> tuple[dict, list[float] | None]:
    """一檔的含息開高低收（試用紀錄、前瞻帳戶、新飆股那本帳共用）→ (價量, 乘上去的倍數；沒有換算＝None)。
    價格起點是 Px（減資、變更面額、配股已換算）：換算過的配股（P.shr）只再乘剩下的現金部分。被口徑連續化（_basis，1.8 倍以上的
    跳動）換算過的，那天漲跌會變成 0：乘回「官方倍數 × 那一跳的倍數」，那天的漲跌才是真的。"""
    from .sxlive import jump_at
    s, bas, d0 = P.s[c], (getattr(P, "basis", {}) or {}).get(c), P.cal[0] if P.cal else ""
    e, shr = [], (getattr(P, "shr", {}) or {}).get(c) or {}
    for d, f, fc in ev:
        if d > d0:
            if d in shr:
                f = fc = f / shr[d]
            r = jump_at(P.cal, bas, s["c"], d)
            e.append((d, f, fc) if r is None else (d, f * r, f * r))
    yd = _yh_days(P, c)
    d1 = next((P.cal[i] for i, x in enumerate(s["c"]) if x and not yd[i]), "9999") if any(yd) else ""   # 官方價的第一天
    k = sum(1 for x in e if x[0] <= d1)                    # 之前的除權：前後都是 Yahoo 價，配股它自己換算過，只剩現金那一半
    F = factor_events(P.cal, _yh_cash(c, e[:k]) + [(d, f) for d, f, _ in e[k:]]) if e else None
    mul = lambda s, F: {**s, **{k: [None if x is None else x * F[i] for i, x in enumerate(s[k])] for k in ("o", "h", "l", "c")}}   # noqa: E731
    s = mul(s, F) if F else s
    G = _unit_jumps(s["h"], s["l"], s["c"], yd, offd)
    if G:
        s, F = mul(s, G), [g * (F[i] if F else 1.0) for i, g in enumerate(G)]
    return s, F


def tr_closes(D, codes, ev: dict | None = None) -> dict[str, tuple[list, list[float]]]:
    """幾檔的含息收盤（和 tr_panel 同一套換算，給只看幾檔的地方：今年逐月表的上線後、「上線以來」）
    → {代號: (對齊 D.cal 的含息收盤；沒交易＝None, 乘上去的倍數)}；完全沒有價格的代號不列。"""
    P = PT.Px(D, list(codes), {c: 1 for c in codes}, nmin=1)
    ev, offd, out = events() if ev is None else ev, _official(P), {}
    for c in P.s:
        s, F = tr_series(P, c, ev.get(c) or [], offd)
        out[c] = (s["c"], F or [1.0] * P.T)
    return out


def tr_panel(P, ev: dict | None = None):
    """每日面板（packtest.Px，價格＝官方原始價）→ 開高低收乘上除權息還原倍數的一份（含息，和研究用的 Panel、對照的報酬指數同一個口徑）。
    P 本身不動；市值、成交值不變。每一檔怎麼算見 tr_series。
    2026-06-03 以前（與零星幾天）是 Yahoo 價：下載日以前的配股它已經還原過，只乘現金那一半，不然配股會還原兩次。
    2026-12-22 審查：試用紀錄與前瞻帳戶原本拿不含股利的價格去比含息的大盤，每年約少算 4 個百分點（c001 2021-11 起 81% 對 121%）。"""
    import copy
    ev = events() if ev is None else ev
    Q = copy.copy(P)
    Q.s, Q._win, Q._el = {}, {}, {}
    offd = _official(P) if getattr(P, "D", None) is not None else None
    for c in P.s:
        Q.s[c] = tr_series(P, c, ev.get(c) or [], offd)[0]
    return Q


class Panel(PT.Px):
    """packtest.Px 介面（s、cap、liq、elig、win…），資料來自 v3 長歷史。"""

    def __init__(self, start: str = "2013-01-01", codes: list[str] | None = None, min_days: int = 60):
        tw = store.read("v3px", "TWII") or {}
        cal = [d for d in tw.get("t") or [] if d >= start]
        self.cal, self.T = cal, len(cal)
        self.ix = {d: i for i, d in enumerate(cal)}
        T, ix = self.T, self.ix
        self.idx, self.idx_o = [None] * T, [None] * T
        for d, o, c in zip(tw.get("t") or [], tw.get("o") or [], tw.get("c") or []):
            if d in ix:
                self.idx[ix[d]], self.idx_o[ix[d]] = c, o
        trq = (store.read_json("v3_tr.json", {}) or {}).get("q") or {}
        self.tr = [trq.get(d) for d in cal]
        snaps = month_end_caps()
        sd = [d for d, _ in snaps]
        kof = [bisect.bisect_right(sd, d) - 1 for d in cal]           # 每天用的月底快照
        ev = events()
        codes = codes if codes is not None else [c for c in store.dates("v3px") if stock(c)]
        self.s, self.cap, self.liq, self.src = {}, {}, {}, {}
        for c in codes:
            doc = store.read("v3px", c)
            if not doc or not doc.get("t"):
                continue
            o, h, l, cl, v, x = ([None] * T for _ in range(6))
            ex = doc.get("a") if doc.get("src") == "yahoo" else doc.get("val")
            for k, d in enumerate(doc["t"]):
                i = ix.get(d)
                if i is None or not doc["c"][k]:
                    continue
                o[i], h[i], l[i], cl[i], v[i] = doc["o"][k], doc["h"][k], doc["l"][k], doc["c"][k], doc["v"][k]
                x[i] = ex[k] if ex else None
            if sum(1 for y in cl if y) < min_days:
                continue
            if doc.get("src") == "yahoo":
                F = factor_yahoo(cal, cl, x, ev.get(c) or [])
                val = [cc * vv if cc and vv else None for cc, vv in zip(cl, v)]
            else:
                F = factor_events(cal, [(d, f) for d, f, _ in ev.get(c) or []])
                val = x
            tr = [None if y is None else y * F[i] for i, y in enumerate(cl)]
            B = PT._basis(tr)
            adj = lambda xs: [None if y is None else y * F[i] / B[i] for i, y in enumerate(xs)]
            self.s[c] = {"o": adj(o), "h": adj(h), "l": adj(l), "c": [None if y is None else y / B[i] for i, y in enumerate(tr)],
                         "v": v}
            self.cap[c] = [snaps[k][1].get(c) if k >= 0 else None for k in kof]
            self.liq[c] = PT._rmean(val, 20, 10)
            self.src[c] = doc.get("src")
        self.codes = sorted(self.s)
        self.lock_n = 0
        self._el: dict = {}
        self._win: dict = {}


QEND = {1: "03-31", 2: "06-30", 3: "09-30", 4: "12-31"}


@store.memo("v3isq")
def mops_quarterly() -> dict[str, dict]:
    """綜合損益表彙總（當年累計 EPS）→ 單季 {代號: {季底: EPS}}：Q1＝累計、Qn＝累計(n) − 累計(n−1)；前一季缺就不算。"""
    cum: dict[str, dict] = {}
    for key, doc in store.load("v3isq"):
        y, q = int(key[:4]), int(key[5])
        for m in ("sii", "otc"):
            for c, v in (doc.get(m) or {}).items():
                cum.setdefault(c, {})[(y, q)] = v
    out: dict[str, dict] = {}
    for c, d in cum.items():
        e = {}
        for (y, q), v in d.items():
            if q == 1:
                e[f"{y}-{QEND[q]}"] = v
            elif (y, q - 1) in d:
                e[f"{y}-{QEND[q]}"] = round(v - d[(y, q - 1)], 4)
        if e:
            out[c] = e
    return out


def load_eps() -> dict[str, dict]:
    """單季 EPS {代號: {季底: EPS}}：公開資訊觀測站彙總表（官方，2013 起）為主，FinMind（v3eps，2012 起）補缺的季。
    配股、改面額、減資的公司換成現在的股數（epsunit；和 Px 的收盤同一個單位）。"""
    from . import epsunit
    out: dict[str, dict] = {}
    for c in store.dates("v3eps"):
        e = (store.read("v3eps", c) or {}).get("eps") or {}
        if e:
            out[c] = dict(e)
    for c, e in mops_quarterly().items():
        out[c] = {**out.get(c, {}), **e}
    un = epsunit.table()
    return {c: epsunit.fill(un.get(c), e) for c, e in out.items()}
