"""籌碼雷達：每條策略的逐筆歷史交易（docs/lab_trades_plan.md；2026-10-15 使用者：「我希望每個策略都會有像是 0050 策略的
逐筆歷史交易，我才能去驗證」）。

兩張表，全部由回測當下的買賣紀錄產生（bt3.account(log=...)，加紀錄前後每期數字完全相同）：
  · 每期表（定期換股的策略）：決定日、買進日、本期名單（新買／續抱）、開盤賣出、本期報酬（資金帳戶）、同期大盤。
    表上每期報酬的平均、中位、正的比例＝策略頁「每月（季）平均」等數字的來源。
  · 逐筆表：每一檔從買進到賣出（續抱的股票不重複買賣，一筆可能跨好幾期）——買賣日期、當時的實際價格、
    期間除權息、報酬（含息、扣來回成本）、同期大盤（加權報酬指數）、入選依據。
價格口徑：回測用含息還原價（股利再投入）；表上顯示當時的實際價格（Raw），股利另列，所以
  報酬 ≈（賣出價 ＋ 期間除權息）÷ 買進價 − 1 − 來回成本（精確值以還原價計，會差一點點）。
"""
from __future__ import annotations

import statistics
from datetime import date

from . import bt3, store

BASE = date(2013, 1, 1)          # 頁面日期編碼：2013-01-01 起第幾天（緊湊陣列）


def dnum(d: str | None) -> int | None:
    return None if not d else (date.fromisoformat(d[:10]) - BASE).days


# ── 當時的實際價格 ────────────────────────────────────────────────────

def tick(p: float) -> float:
    """台股升降單位（股票；2013 起）。"""
    return 0.01 if p < 10 else 0.05 if p < 50 else 0.1 if p < 100 else 0.5 if p < 500 else 1.0 if p < 1000 else 5.0


@store.memo("heat/turnover.json.gz", "heat/taiex.json.gz")
def twdays() -> list[str]:
    """台股真的有開盤的日子（證交所 FMTQIK；1997-07 起）。交易日曆只看這一份：Yahoo 的加權指數與個股在颱風停市日有假的一列、
    補班的星期六整天沒有，2025-08-01 個股也沒有（wiki/lab/heat-tw.md 踩過的坑 3-⑦；2026-12-23 又踩一次）。"""
    from . import heatcalc, heatdata as HD
    return heatcalc.calendar({k: HD.load(k) for k in ("turnover", "taiex")})[0]


def load_ev() -> dict[str, list[tuple]]:
    """代號 → [(除權息日, 前收, 參考價, 類別, 值, 現金, 每仟股配股)]，依日期排。"""
    out: dict[str, list[tuple]] = {}
    for _, doc in store.load("divtw"):
        for r in doc.get("rows") or []:
            d, c, val, typ, before, ref = r[0], r[1], r[2], r[3], r[4], r[5]
            if before and ref and 0 < ref < before:
                out.setdefault(c, []).append((d, before, ref, typ, val if val else before - ref, val if typ == "息" else None, None))
    for _, doc in store.load("v3div"):
        for r in doc.get("rows") or []:
            d, c, before, ref, cash, stk = r[0], r[1], r[2], r[3], r[4], r[5]
            if before and ref and 0 < ref < before:
                typ = "權息" if cash and stk else "權" if stk else "息"
                out.setdefault(c, []).append((d, before, ref, typ, before - ref, cash or None, stk or None))
    for c in out:
        out[c].sort()
    return out


def divs_in(ev: dict, c: str, d0: str, d1: str) -> list[list]:
    """持有期間的除權息：除權息日在「買進日之後、賣出日當天或之前」（持有到除權息日開盤＝有領）。
    → [[除權息日, 類別, 每股值（除權息前收 − 參考價）, 除權息前收, 參考價]]"""
    return [[e[0], e[3], round(e[4], 2), e[1], e[2]] for e in ev.get(c) or [] if d0 < e[0] <= d1]


def cut_in(U: dict, c: str, d0: str, d1: str) -> int:
    """持有期間（買進日之後、賣出日當天或之前）減資或變更面額過＝1。U＝packtest.units()。"""
    return int(any(d0 < e[0] <= d1 for e in U.get(c) or []))


class Raw:
    """回測長歷史的「當時價格」：v3px 就是官方每日行情，直接讀（2026-12-23 以前是 Yahoo 換算過的價，要倒推回去）。"""

    def __init__(self):
        self.ev = load_ev()
        self._doc: dict[str, dict] = {}
        self._day: dict[str, dict] = {}

    def px(self, c: str, d: str, opn: bool) -> float | None:
        """當時的開盤或收盤價；那天沒有成交＝None。長歷史之後的日子看每日分片。"""
        if c not in self._doc:
            doc = store.read("v3px", c) or {}
            self._doc[c] = {**doc, "ix": {x: i for i, x in enumerate(doc.get("t") or [])}}
        doc = self._doc[c]
        i = doc["ix"].get(d)
        if i is not None:
            return doc["o" if opn else "c"][i]
        if d not in self._day:
            self._day[d] = store.read("mkt", d) or {}
        q = next((x for k in ("q_tw", "q_tp") if (x := (self._day[d].get(k) or {}).get(c))), None)
        return q[0 if opn else 3] if q else None

    def divs(self, c: str, d0: str, d1: str) -> list[list]:
        return divs_in(self.ev, c, d0, d1)


# ── 帳戶紀錄 → 買到賣 ────────────────────────────────────────────────

def trips(log: list) -> tuple[list[dict], list[dict]]:
    """bt3.account 的 log → (每一筆買到賣, 沒買到的)。
    買到賣：{c, k0 買進那一期, j 買進日, o 買進價, k1 賣出那一期, i 賣出日, p 賣出價, op 開盤賣?, how 賣出原因}；
    帳戶結束時還沒賣的 k1／i／p＝None（持有中）。沒買到：{c, k, j, why}。"""
    pos: dict[str, dict] = {}
    out, skip = [], []
    for e in log:
        if e[0] == "b":
            pos[e[2]] = {"c": e[2], "k0": e[1], "j": e[3], "o": e[4]}
        elif e[0] == "s":
            b = pos.pop(e[2], None)
            if b:
                out.append({**b, "k1": e[1], "i": e[3], "p": e[4], "op": e[5], "how": e[6]})
        elif e[0] == "x":
            skip.append({"c": e[2], "k": e[1], "j": e[3], "why": e[4]})
    for b in pos.values():
        out.append({**b, "k1": None, "i": None, "p": None, "op": None, "how": "open"})
    out.sort(key=lambda x: (x["j"], x["c"]))
    return out, skip


def trip_ret(o: float, p: float, b: str) -> float:
    """單筆報酬（%）：同 bt3.account 的成本算法——買進花「金額 ×（1＋買進成本）」、賣出拿「股數 × 價 ×（1－賣出成本）」。"""
    return ((p / o) * (1 - bt3.side_cost(b, True)) / (1 + bt3.side_cost(b, False)) - 1) * 100


def trv(tr: list, i: int | None) -> float | None:
    """加權報酬指數：第 i 個交易日或之前最近一個有值的日子（同 bt3l._trv）。"""
    if i is None:
        return None
    for k in range(i, max(i - 10, -1), -1):
        if 0 <= k < len(tr) and tr[k]:
            return tr[k]
    return None


def mk_ret(tr: list, j: int, i: int, op: bool) -> float | None:
    """同期大盤（%）：買進前一天收盤 → 賣出日收盤（開盤賣出則到前一天收盤）。指數沒有開盤價。"""
    a, b = trv(tr, j - 1), trv(tr, i - 1 if op else i)
    return round((b / a - 1) * 100, 2) if a and b else None


def build(cal: list[str], periods: list, units: list[dict], log: list, b: str, tr: list, *,
          raw: Raw | None = None, px=None, scores: dict | None = None, info=None, fw_from: str | None = None,
          roll: bool = False, divs=None) -> dict:
    """一條定期換股策略的逐筆交易。

    cal＝交易日曆；periods＝account 用的 [(t, x, picks)]；units＝account 的 units（同 periods 的 t）；log＝account 的紀錄；
    tr＝加權報酬指數（與 cal 對齊）；raw＝長歷史實際價（Raw）；px(c, i, opn)＝沒有 raw 時的價格（每日資料本來就是當時價），
    divs(c, 買進日, 賣出日)＝這時的除權息（同 Raw.divs 的格式）；
    scores＝{t: {代號: 分數}}（名次、宇宙檔數）；info(c, t)＝入選依據的附加數字（月營收年增、EPS）；
    fw_from＝起算日（之後決定的期別標前瞻）；roll＝期期相連的策略（月營收）：資料最後一期的「期末收盤全部賣」是回測
    結束的結算、不是規則上的賣出（實際上會續抱或換股）→ 每期表 end＝2、逐筆的賣出原因 bt。
    逐筆另給「還原倍數」mul＝（還原價賣出 ÷ 還原價買進）÷（實際賣出價 ÷ 實際買進價）：報酬＝賣出價 ÷ 買進價 × mul × 成本 − 1，
    可以逐筆驗算。持有期間減資或變更面額過的標 kc＝1（例 3532 2018 減資一半、2408 2014 減資九成）。
    → {"per": [每期], "tr": [每筆], "chk": 核對統計}"""
    from . import packtest as PT
    by_t, U = {u["t"]: u for u in units}, PT.units()
    tp, skips = trips(log)
    picks_k = {k: set(p[2]) for k, p in enumerate(periods)}
    ev_k: dict[int, dict[str, list]] = {}
    for e in log:
        if e[0] == "b":
            ev_k.setdefault(e[1], {}).setdefault("new", []).append(e[2])
        elif e[0] == "s" and e[5]:
            ev_k.setdefault(e[1], {}).setdefault("drop", []).append(e[2])
        elif e[0] == "x":
            ev_k.setdefault(e[1], {}).setdefault("skip", []).append(e[2])
    order: dict[int, dict[str, int]] = {}

    def rank(t, c):
        sc = (scores or {}).get(t) or {}
        if c not in sc:
            return None, len(sc) or None, None
        if t not in order:
            order[t] = {z: n + 1 for n, z in enumerate(sorted(sc, key=lambda z: (-sc[z], z)))}
        return order[t][c], len(sc), sc[c]

    per = []
    for k, (t, x, picks) in enumerate(periods):
        u = by_t.get(t)
        if not u or u.get("r") is None:
            continue
        e = ev_k.get(k) or {}
        nxt = periods[k + 1][0] if k + 1 < len(periods) else None
        a, z = trv(tr, t), trv(tr, x)
        scs = [rank(t, c)[2] for c in picks]
        per.append({"d": cal[t], "bd": cal[t + 1] if t + 1 < len(cal) else None, "ed": cal[x], "r": round(u["r"], 3),
                    "mk": round((z / a - 1) * 100, 2) if a and z else None,
                    "pk": list(picks), "new": e.get("new") or [], "drop": e.get("drop") or [], "skip": e.get("skip") or [],
                    "sc": [None if v is None else round(v, 1) for v in scs],
                    "end": 2 if roll and nxt is None else nxt != x, "nu": len((scores or {}).get(t) or {}) or None,
                    "fw": bool(fw_from and cal[t] >= fw_from)})
    last_k = len(periods) - 1

    def price(c, i, opn):
        v = None if i is None else raw.px(c, cal[i], opn) if raw is not None else px(c, i, opn) if px else None
        return round(v, 2) if v else None

    def sold(c, i, j, opn):
        """賣出價；那天停牌（多半是減資換股）沒有價＝停牌前最後收盤，和帳戶算報酬用的同一個（真的照做要等恢復買賣才賣得掉）。"""
        return price(c, i, opn) or next((v for k in range(i - 1, max(j - 1, i - 60), -1) if (v := price(c, k, False))), None)

    rows = []
    for q in tp:
        if q["i"] is None:
            continue                                      # 帳戶結束時還沒賣（研究與前瞻都只跑已到期的期別，不會發生）
        t = periods[q["k0"]][0]
        bp, sp = price(q["c"], q["j"], True), sold(q["c"], q["i"], q["j"], q["op"])
        last_pick = max((k for k in range(q["k0"], q["k1"] + 1) if q["c"] in picks_k.get(k, ())), default=q["k0"])
        rk, nu, sc = rank(t, q["c"])
        dv = (raw.divs if raw is not None else divs or (lambda *a: []))(q["c"], cal[q["j"]], cal[q["i"]])
        mul = (q["p"] / q["o"]) / (sp / bp) if bp and sp and q["o"] and q["p"] else None
        rows.append({"c": q["c"], "d": cal[t], "bd": cal[q["j"]], "bp": bp, "sd": cal[q["i"]], "sp": sp, "so": q["op"],
                     "np": sum(1 for k in range(q["k0"], last_pick + 1) if q["c"] in picks_k.get(k, ())),
                     "hd": q["i"] - q["j"] + (0 if q["op"] else 1), "dv": [x[:3] for x in dv],
                     "mul": None if mul is None else round(mul, 4), "kc": cut_in(U, q["c"], cal[q["j"]], cal[q["i"]]),
                     "r": round(trip_ret(q["o"], q["p"], b), 2), "mk": mk_ret(tr, q["j"], q["i"], q["op"]),
                     "how": "bt" if roll and q["k1"] == last_k and q["how"] in ("end", "endlock") else q["how"],
                     "rk": rk, "nu": nu, "sc": None if sc is None else round(sc, 2),
                     "info": info(q["c"], t) if info else None, "fw": bool(fw_from and cal[t] >= fw_from), "st": "closed"})
    for sk in skips:
        t = periods[sk["k"]][0]
        rk, nu, sc = rank(t, sk["c"])
        bp = price(sk["c"], sk["j"], True)
        rows.append({"c": sk["c"], "d": cal[t], "bd": cal[sk["j"]], "bp": bp, "st": "skip", "why": sk["why"], "rk": rk, "nu": nu,
                     "sc": None if sc is None else round(sc, 2), "info": info(sk["c"], t) if info else None,
                     "fw": bool(fw_from and cal[t] >= fw_from)})
    rows.sort(key=lambda r: (r["bd"], r["c"]))
    return {"per": per, "tr": rows, "chk": check(per, rows)}


def check(per: list[dict], rows: list[dict]) -> dict:
    """核對統計（頁面一句話＋測試）：每期報酬的平均、中位、正的比例；逐筆平均、正的比例。"""
    rs = [p["r"] for p in per if p.get("r") is not None]
    ts = [r["r"] for r in rows if r.get("st") == "closed" and r.get("r") is not None]
    out = {"np": len(rs), "nt": len(ts)}
    if rs:
        out.update({"avg": round(statistics.mean(rs), 2), "med": round(statistics.median(rs), 2),
                    "win": round(100 * sum(1 for x in rs if x > 0) / len(rs))})
    if ts:
        out.update({"tavg": round(statistics.mean(ts), 2), "twin": round(100 * sum(1 for x in ts if x > 0) / len(ts))})
    return out


# ── 頁面緊湊陣列 ──────────────────────────────────────────────────────

PER_COLS = ["d", "bd", "ed", "r", "mk", "pk", "new", "drop", "skip", "sc", "end", "nu"]
# 常用的在前、少用的在後，尾端空值省略（頁面讀不到＝null）。st：c 已出場／o 持有中／s 沒進場。
# how（賣出原因）：月營收、財報驚喜用代碼 d＝不在新名單開盤賣、l＝鎖跌停順延、e＝期末收盤賣、el＝期末遇鎖跌停順延、
# bt＝回測資料最後一期的結算（期期相連的策略才有）；其他策略是文字。
# 前瞻（起算日之後決定）由頁面用決定日 ≥ since 判斷，不另存。
TR_COLS = ["c", "d", "bd", "bp", "sd", "sp", "r", "mk", "st", "hd", "how", "so", "np", "rk", "sc", "info", "dv", "mul", "kc", "why", "g"]
_HOW = {"drop": "d", "lock": "l", "end": "e", "endlock": "el"}
_ST = {"closed": "c", "open": "o", "skip": "s"}


def _trim(row: list) -> list:
    while row and row[-1] in (None, [], 0, False) and not (row[-1] == 0 and len(row) <= 8):
        row.pop()
    return row


def pack(doc: dict) -> dict:
    """→ {"per": [[...PER_COLS]], "tr": [[...TR_COLS]]}，日期改成 2013-01-01 起第幾天（頁面 tnD() 還原）。"""
    def per_row(p):
        return [dnum(p["d"]), dnum(p["bd"]), dnum(p["ed"]), p["r"], p["mk"], p["pk"], p["new"], p["drop"], p["skip"],
                p["sc"], int(p["end"] or 0), p["nu"]]

    def tr_row(r):
        dv = [[dnum(x[0]), x[1], x[2]] for x in r.get("dv") or []]
        mul = r.get("mul")
        return _trim([r["c"], dnum(r["d"]), dnum(r.get("bd")), r.get("bp"), dnum(r.get("sd")), r.get("sp"), r.get("r"),
                      r.get("mk"), _ST.get(r.get("st"), r.get("st")), r.get("hd"), _HOW.get(r.get("how"), r.get("how")),
                      1 if r.get("so") else 0, r.get("np"), r.get("rk"), r.get("sc"), r.get("info"), dv,
                      None if mul is None or abs(mul - 1) < 0.0005 else mul, r.get("kc") or 0, r.get("why"), r.get("g")])
    out = {"per": [per_row(p) for p in doc.get("per") or []], "tr": [tr_row(r) for r in doc.get("tr") or []],
           "chk": doc.get("chk")}
    if doc.get("cur"):                                 # 目前這一期（還沒到出場日）：決定日與可選股票數，給「持有中」列的名次
        out["cur"] = [dnum(doc["cur"]["d"]), doc["cur"].get("nu")]
    return out


# ── 入選依據（頁面「依據」欄） ──────────────────────────────────────────

def info_p7(cal: list[str]):
    """月營收驚喜：(代號, 決定日索引) → [年增率 %]（官方彙總表；營收月份＝決定日的上一個月；分數＝標準差倍數另存 sc）。"""
    from . import packtest as PT
    ym_of = dict(PT.rev_forms(cal))
    docs: dict[str, dict] = {}

    def f(c, t):
        ym = ym_of.get(t)
        if not ym:
            return None
        if ym not in docs:
            docs[ym] = (store.read("rev", ym) or {}).get("s") or {}
        v = docs[ym].get(c)
        return None if not v or v[1] is None else [round(v[1], 1)]
    return f


def info_p3(cal: list[str], eps: dict):
    """財報驚喜：(代號, 決定日索引) → [季底, 當季 EPS, 去年同季 EPS]。"""
    from . import packtest as PT
    q_of = {}
    for q in sorted({q for e in eps.values() for q in e}):
        t = PT.form_after_deadline(cal, PT.deadline(q))
        if t is not None:
            q_of.setdefault(t, q)

    def f(c, t):
        q = q_of.get(t)
        e = eps.get(c) or {}
        if not q or q not in e:
            return None
        py = PT._prev_year(q)
        return [q, round(e[q], 2), None if py not in e else round(e[py], 2)]
    return f


# ── 既有策略（共識加碼、臺灣50、長線、高股息）的逐筆交易 → 同一種緊湊陣列 ─────────────────

def pack_simple(trs: list[dict], since: str | None, *, grp: str | None = None, info=None) -> dict:
    """既有策略的交易紀錄（strategy／tw50study／growth 的 dict：c, d, bd, sd, entry, exit|now, held|hd, r, x, why, st…）
    → pack() 同格式。同期大盤＝r − x（原本就對加權指數算的超額）；grp＝分組欄位（臺灣50＝審核）；info(t)＝依據欄。
    這幾條的成績本來就由逐筆交易算（每筆或每次審核平均），逐筆表就是原始資料。"""
    rows = []
    for t in trs:
        st = t.get("st")
        if st not in ("closed", "open", "skip"):
            continue
        r = t.get("r")
        rows.append({"c": t.get("c"), "d": t.get("d"), "bd": t.get("bd"), "bp": t.get("entry"),
                     "sd": t.get("sd") if st == "closed" else None,
                     "sp": t.get("exit") if st == "closed" else t.get("now"), "so": bool(t.get("so")),
                     "hd": t.get("hd") if t.get("hd") is not None else t.get("held"),
                     "r": r, "mk": None if r is None or t.get("x") is None else round(r - t["x"], 2),
                     "how": t.get("why") if st != "skip" else None, "why": t.get("why") if st == "skip" else None,
                     "st": st, "fw": bool(since and (t.get("d") or "") >= since), "g": t.get(grp) if grp else None,
                     "info": info(t) if info else None, "kc": 0})
    rows.sort(key=lambda x: (x.get("bd") or x.get("d") or "", x["c"] or ""))
    return {"per": [], "tr": pack({"tr": rows})["tr"]}


def reprice(packed: dict | None, raw: Raw) -> None:
    """既有策略（共識加碼、臺灣50、長線、高股息）用換成現在股數單位的價格回測 → 逐筆表的買賣價改寫成當時的實際價格，報酬不動；
    配股、減資造成的差異寫進還原倍數（mul），報酬＝賣出價 ÷ 買進價 × mul − 1 − 成本仍可驗算。
    持有期間的除權息另列（這幾條的報酬不含現金股利，列出來供對照）。"""
    from . import packtest as PT
    I, U = {c: k for k, c in enumerate(TR_COLS)}, PT.units()
    iso = lambda n: (BASE.fromordinal(BASE.toordinal() + n)).isoformat()                    # noqa: E731
    for row in (packed or {}).get("tr") or []:
        if len(row) <= I["st"] or row[I["st"]] not in ("c", "o") or row[I["bd"]] is None:
            continue
        row += [None] * (len(TR_COLS) - len(row))
        c, bd, sd = row[I["c"]], iso(row[I["bd"]]), iso(row[I["sd"]]) if row[I["sd"]] is not None else None
        k = {}
        for pk, d, opn in (("bp", bd, True), ("sp", sd, bool(row[I["so"]]))):
            v = row[I[pk]]
            now = raw.px(c, d, opn) if v and d else None
            k[pk] = v / now if now else 1.0
            row[I[pk]] = round(now, 2) if now else v
        if abs(k["sp"] / k["bp"] - 1) >= 0.0005:
            row[I["mul"]] = round(k["sp"] / k["bp"], 4)
        row[I["kc"]] = cut_in(U, c, bd, sd or "9999")
        if sd:
            row[I["dv"]] = [[dnum(x[0]), x[1], x[2]] for x in raw.divs(c, bd, sd)]
        _trim(row)
