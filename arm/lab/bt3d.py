"""回測 v3 長歷史面板（docs/backtest_v3_plan.md 第 10 節）：把 v3px／v3me／除權息組成 bt3 引擎用的面板。

口徑：
  · 價格＝還原權息（含息總報酬）：官方每日行情（當時的成交價），除權息、減資、變更面額照交易所的「參考價 ÷ 前收」由新往舊累乘
    （現金、配股、退還的股款都在內）。這個口徑下除權息日的漲停判斷剛好以參考價為基準（同交易所規則）。
  · 市值＝最近一個月底（含當天）的官方收盤 × 發行股數；20 日均成交值＝官方成交金額。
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
    兩欄都空白（2013～2026 共 505 筆，前收與參考價有差）→ None（現金部分不知道）。"""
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


@store.memo("v3me_tw", "v3me_tp", "divtw", "v3div", "stkdiv.json", "unitchg.json")
def month_end_caps() -> list[tuple[str, dict]]:
    """[(月底日, {代號: 市值})]，上市＋上櫃同月合併，依日期排序。"""
    by: dict[str, tuple[str, dict]] = {}
    for kind in ("v3me_tw", "v3me_tp"):
        for ym, doc in PT.me_load(kind):
            d0, m0 = by.get(ym, ("", {}))
            caps = {c: px * sh for c, (px, sh) in (doc.get("s") or {}).items() if px and sh}
            by[ym] = (max(d0, doc.get("d") or ""), {**m0, **caps})
    return sorted(by.values())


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


JUMP = 0.11                          # 台股一天最多漲跌 10%：超過就不是真的漲跌
HALT = 4                             # 減資、換股面額一定先停牌：中間至少少這麼多個交易日


def _unit_jumps(h: list, l: list, c: list, offd: list[bool] | None = None, n0: int = 0) -> list[float] | None:
    """備援：官方減資、變更面額表（packtest.units）還沒抓到的，停牌後第一天、除權息都算進去之後還跳超過漲跌停＝股數單位變了，
    不是漲跌 → 更早的價格換到新的單位，參考價用「漲跌停 ±10% 裝得下當天最高、最低價」的範圍中點估。沒有這種日子＝None。
    offd＝那天官方收盤（上市、上櫃）都有：只有這種日子沒有價格才算停牌，官方檔缺幾天不算。n0＝官方表還沒看到的第一天：更早的一律以官方表為準
    （2026-12-23 審查：138 天命中 4 件，全是冷門股好幾天沒成交之後真的跌 12～16%，被當成換單位抹掉）。"""
    G, hit, g, later = [1.0] * len(c), False, 1.0, None
    for i in range(len(c) - 1, -1, -1):
        if c[i] is None:
            G[i] = g
            continue
        halt = later is not None and (later - i if offd is None else 1 + sum(offd[i + 1:later])) >= HALT
        if halt and later >= n0 and abs(c[later] / c[i] - 1) > JUMP:
            hi, lo = h[later] or c[later], l[later] or c[later]
            g *= (hi / 1.1 + lo / 0.9) / 2 / c[i]
            hit = True
        G[i], later = g, i
    return G if hit else None


def _official(P) -> tuple[list[bool], int]:
    """_unit_jumps 的 (offd, n0)：官方收盤齊不齊、四張減資與面額表都抓到哪一天了（之後的第一天）。"""
    mk = getattr(getattr(P, "D", None), "mkt", None) or {}
    at = (store.read_json("unitchg.json", {}) or {}).get("at") or {}
    seen = min(str(x)[:10] for x in at.values()) if len(at) >= 4 else ""
    return [bool((mk.get(d) or {}).get("q_tw") and (mk.get(d) or {}).get("q_tp")) for d in P.cal], bisect.bisect_right(P.cal, seen)


def tr_series(P, c: str, ev: list[tuple], offd: tuple | None = None) -> tuple[dict, list[float] | None]:
    """一檔的含息開高低收（試用紀錄、前瞻帳戶、新飆股那本帳共用）→ (價量, 乘上去的倍數；沒有換算＝None)。
    價格起點是 Px（減資、變更面額、配股已換算）：換算過的配股（P.shr）只再乘剩下的現金部分。被口徑連續化（_basis，1.8 倍以上的
    跳動）換算過的，那天漲跌會變成 0：乘回「官方倍數 × 那一跳的倍數」，那天的漲跌才是真的。offd＝_official(P)。"""
    from .sxlive import jump_at
    s, bas, d0 = P.s[c], (getattr(P, "basis", {}) or {}).get(c), P.cal[0] if P.cal else ""
    e, shr = [], (getattr(P, "shr", {}) or {}).get(c) or {}
    for d, f, _ in ev:
        if d > d0:
            e.append((d, f / shr.get(d, 1.0) * (jump_at(P.cal, bas, s["c"], d) or 1.0)))
    F = factor_events(P.cal, e) if e else None
    mul = lambda s, F: {**s, **{k: [None if x is None else x * F[i] for i, x in enumerate(s[k])] for k in ("o", "h", "l", "c")}}   # noqa: E731
    s = mul(s, F) if F else s
    G = _unit_jumps(s["h"], s["l"], s["c"], *(offd or ()))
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
        from . import trades, v3data
        end = v3data.px_last()
        self.cal = cal = [d for d in trades.twdays() if start <= d <= end]
        self.T = T = len(cal)
        self.ix = ix = {d: i for i, d in enumerate(cal)}
        tw = v3data.twii()
        self.idx, self.idx_o = [(tw.get(d) or [None] * 4)[3] for d in cal], [(tw.get(d) or [None])[0] for d in cal]
        trq = (store.read_json("v3_tr.json", {}) or {}).get("q") or {}
        self.tr = [trq.get(d) for d in cal]
        snaps = month_end_caps()
        sd = [d for d, _ in snaps]
        kof = [bisect.bisect_right(sd, d) - 1 for d in cal]           # 每天用的月底快照
        ev, U, H = events(), PT.units(), PT.share_events()
        if codes is None:                                              # 市值門檻最低 40 億：從來沒到過的不會合格，不必載入
            big = v3data.me_caps()
            codes = [c for c in store.dates("v3px") if stock(c) and big.get(c, 0.0) >= v3data.CAP_FETCH]
        self.s, self.cap, self.liq, self.mul = {}, {}, {}, {}      # mul＝現在的股數單位 ÷ 當時的（同 Px.mul）；沒有換過的不列
        for c in codes:
            doc = store.read("v3px", c)
            if not doc or not doc.get("t"):
                continue
            X = {k: [None] * T for k in v3data.COLS}
            for k, d in enumerate(doc["t"]):
                i = ix.get(d)
                if i is not None and doc["c"][k]:
                    for n in v3data.COLS:
                        X[n][i] = doc[n][k]
            if sum(1 for y in X["c"] if y) < min_days:
                continue
            un = PT.unit_days(cal, X["c"], U.get(c) or [])
            K = PT._after(PT.share_days(cal, X["c"], H.get(c) or []) + un, T)      # 股數的倍數（配股、減資、面額；不含現金股利）：量要除它，單位才和最近一天一樣
            F = factor_events(cal, sorted([(d, f) for d, f, _ in ev.get(c) or []] + [(cal[i], m) for i, m in un]))
            self.s[c] = {**{k: [None if y is None else y * F[i] for i, y in enumerate(X[k])] for k in ("o", "h", "l", "c")}, "v": [None if y is None else y / K[i] for i, y in enumerate(X["v"])]}
            if any(k != 1.0 for k in K):
                self.mul[c] = K
            self.cap[c] = [snaps[k][1].get(c) if k >= 0 else None for k in kof]
            self.liq[c] = PT._rmean(X["val"], 20, 10)
        self.codes = sorted(self.s)
        self.lock_n = 0
        self._el: dict = {}
        self._win: dict = {}


QEND = {1: "03-31", 2: "06-30", 3: "09-30", 4: "12-31"}


@store.memo("v3isq", "fsq")
def mops_quarterly() -> dict[str, dict]:
    """綜合損益表彙總（當年累計 EPS）→ 單季 {代號: {季底: EPS}}：Q1＝累計、Qn＝累計(n) − 累計(n−1)；前一季缺就不算。
    v3isq 一季只抓一次（期限隔天），晚報的公司不在裡面（2026 第 3 季少 121 家）→ 用同一張表、會補抓的 fsq 補。"""
    cum: dict[str, dict] = {}
    for key, doc in store.load("v3isq"):
        y, q = int(key[:4]), int(key[5])
        for m in ("sii", "otc"):
            for c, v in (doc.get(m) or {}).items():
                cum.setdefault(c, {})[(y, q)] = v
    for key, doc in store.load("fsq"):
        y, q = int(key[:4]), int(key[5])
        for m in ("sii", "otc"):
            for c, r in (doc.get("is_" + m) or {}).items():
                if r.get("eps") is not None:
                    cum.setdefault(c, {}).setdefault((y, q), r["eps"])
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
