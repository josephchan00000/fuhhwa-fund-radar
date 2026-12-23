"""景氣溫度頁的資料層（docs/lab_heat_plan.md 第 7 節）。

存檔：data/lab/heat/{名稱}.json.gz，{"src": 來源, "d": {日期或 YYYY-MM: 值}}（store.write，內容沒變不改寫）。
抓取只在 CI（本容器的 proxy 擋這些站）；這支檔先放「用 repo 既有資料就能算」的部分：

廣度（第三版 T5、T6、T7）：每檔日線用 bt3d.Panel（2013 起、含已下市、含息還原），範圍＝當天最近一個月底市值 ≥ 40 億
（月底快照，事前看得到的名單；不用「現在夠大」挑股票，免得把日後長大的股票放進過去的名單）。
"""
from __future__ import annotations

from collections import deque

from . import store

KIND = "heat"
CAP_MIN = 40e8


def save(name: str, src: str, d: dict) -> bool:
    return store.write(KIND, name, {"src": src, "d": dict(sorted(d.items()))})


def load(name: str) -> dict:
    return (store.read(KIND, name) or {}).get("d") or {}


def waiting(name: str, now, day: int, hour: int, j: int | None = None) -> bool:
    """公布日重抓（docs/macrocal_fill_plan.md 第二段）：上個月的數字照時程該出來了（本月第 day 天起、台北 hour 點以後）
    而序列還沒有（j＝看第幾欄）＝還在等。月資料本來一天成功抓一次，早上抓到舊月份就要等到隔天；
    在等的那幾天晚上的班次不受一天一次的限制，行事曆補值當晚就拿得到。"""
    if now.day < day or now.hour < hour:
        return False
    y, m = (now.year, now.month - 1) if now.month > 1 else (now.year - 1, 12)
    v = load(name).get(f"{y:04d}-{m:02d}")
    if j is not None:
        v = v[j] if isinstance(v, (list, tuple)) and len(v) > j else None
    return v is None


def breadth(P, cap_min: float = CAP_MIN) -> dict[str, list]:
    """→ {"cal", "adv", "dec", "above", "n60", "hi", "lo", "n250"}（逐日家數）。P＝bt3d.Panel。
    上漲／下跌：還原收盤比前一天高／低；站上 60 日線：還原收盤 > 近 60 日平均（60 天都要有價）；
    創新高／新低：還原收盤 ≥／≤ 近 250 日最高／最低（250 天裡至少 240 天有價）。"""
    T = P.T
    adv, dec, above, n60, hi, lo, n250 = ([0] * T for _ in range(7))
    for c in P.codes:
        cl, cap = P.s[c]["c"], P.cap[c]
        s60 = 0.0
        q60: deque = deque()
        qmax: deque = deque()                      # 250 日最高（遞減佇列，存索引）
        qmin: deque = deque()
        cnt250 = 0
        for i in range(T):
            x = cl[i]
            # 60 日平均（連續 60 天有價）
            if x is None:
                s60, q60 = 0.0, deque()
            else:
                q60.append(x)
                s60 += x
                if len(q60) > 60:
                    s60 -= q60.popleft()
            # 250 日最高最低（有價的天數）
            if x is not None:
                while qmax and cl[qmax[-1]] <= x:
                    qmax.pop()
                qmax.append(i)
                while qmin and cl[qmin[-1]] >= x:
                    qmin.pop()
                qmin.append(i)
                cnt250 += 1
            j = i - 250
            if j >= 0 and cl[j] is not None:
                cnt250 -= 1
            while qmax and qmax[0] <= i - 250:
                qmax.popleft()
            while qmin and qmin[0] <= i - 250:
                qmin.popleft()
            if x is None or not cap[i] or cap[i] < cap_min:
                continue
            p = cl[i - 1] if i > 0 else None
            if p is not None:
                if x > p:
                    adv[i] += 1
                elif x < p:
                    dec[i] += 1
            if len(q60) == 60:
                n60[i] += 1
                if x > s60 / 60:
                    above[i] += 1
            if cnt250 >= 240:
                n250[i] += 1
                if qmax[0] == i:                   # 今天就是 250 日內最高（同價也算）
                    hi[i] += 1
                if qmin[0] == i:
                    lo[i] += 1
    return {"cal": list(P.cal), "adv": adv, "dec": dec, "above": above, "n60": n60, "hi": hi, "lo": lo, "n250": n250}


def breadth_ind(b: dict) -> dict[str, dict]:
    """廣度 → 三個指標的原始值 {指標: {日期: 值（%）}}：T5 上漲家數占比（10 日）、T6 站上 60 日線比例、T7 新高減新低（20 日平均）。"""
    cal, adv, dec = b["cal"], b["adv"], b["dec"]
    out: dict[str, dict] = {"T5": {}, "T6": {}, "T7": {}}
    for i, d in enumerate(cal):
        if i >= 9:
            a = sum(adv[i - 9:i + 1])
            z = a + sum(dec[i - 9:i + 1])
            if z >= 100:
                out["T5"][d] = round(100.0 * a / z, 3)
        if b["n60"][i] >= 100:
            out["T6"][d] = round(100.0 * b["above"][i] / b["n60"][i], 3)
        if i >= 19:
            xs = [(b["hi"][k] - b["lo"][k]) / b["n250"][k] for k in range(i - 19, i + 1) if b["n250"][k] >= 100]
            if len(xs) == 20:
                out["T7"][d] = round(100.0 * sum(xs) / 20, 3)
    return out


class ShardPanel:
    """官方每日分片（data/lab/mkt，上市 q_tw＋上櫃 q_tp，2024-11 起）組成和 bt3d.Panel 同介面的小面板：
    收盤依除權息與減資、變更面額還原（參考價 ÷ 前收）、市值＝最近一個月底快照。v3px 只在重找規則時才接上新的日子，
    每天的廣度改用分片算；兩種算法在重疊的日子對照過（tests/test_heat.py）。"""

    def __init__(self, since: str | None = None):
        import bisect

        from . import bt3d, packtest as PT
        from .v3data import stock
        days = []
        for d, doc in store.load("mkt", since=since):
            if len(doc.get("q_tw") or {}) >= 500:
                days.append((d, doc))
        self.cal = [d for d, _ in days]
        self.T = len(self.cal)
        ix = {d: i for i, d in enumerate(self.cal)}
        raw: dict[str, list] = {}
        for i, (d, doc) in enumerate(days):
            for part in ("q_tw", "q_tp"):
                for c, q in (doc.get(part) or {}).items():
                    if stock(c) and q and len(q) > 3 and q[3]:
                        raw.setdefault(c, [None] * self.T)[i] = q[3]
        ev, U = bt3d.events(), PT.units()
        snaps = bt3d.month_end_caps()
        sd = [d for d, _ in snaps]
        kof = [bisect.bisect_right(sd, d) - 1 for d in self.cal]
        self.s, self.cap = {}, {}
        for c, cl in raw.items():
            F = bt3d.factor_events(self.cal, sorted([(d, f) for d, f, _ in ev.get(c) or []]
                                                    + [(self.cal[i], m) for i, m in PT.unit_days(self.cal, cl, U.get(c) or [])]))
            self.s[c] = {"c": [None if x is None else x * F[i] for i, x in enumerate(cl)]}
            self.cap[c] = [snaps[k][1].get(c) if k >= 0 else None for k in kof]
        self.codes = sorted(self.s)
        self.ix = ix


def extend(P, SP) -> None:
    """把分片面板 SP 在 P 最後一天之後的日子接到 P（就地修改）：每檔在 P 最後一天（或之前最近有價的一天）
    兩邊都有價時，用比例接續（P 的還原價 × 分片還原價的變化）；P 沒有的股票只用分片的價格。"""
    import bisect

    from . import bt3d
    last = P.cal[-1] if P.cal else ""
    add = [d for d in SP.cal if d > last]
    if not add:
        return
    n0 = P.T
    P.cal = list(P.cal) + add
    P.T = len(P.cal)
    P.ix = {d: i for i, d in enumerate(P.cal)}
    snaps = bt3d.month_end_caps()
    sd = [d for d, _ in snaps]
    kof = [bisect.bisect_right(sd, d) - 1 for d in add]
    caps_add = lambda c: [snaps[k][1].get(c) if k >= 0 else None for k in kof]   # noqa: E731
    for c in sorted(set(P.s) | set(SP.s)):
        sc = (SP.s.get(c) or {}).get("c")
        ext = [None] * len(add)
        if sc:
            vals = [sc[SP.ix[d]] for d in add]
            base = (P.s.get(c) or {}).get("c")
            if base is not None:
                i = next((i for i in range(n0 - 1, -1, -1) if base[i] and P.cal[i] in SP.ix and sc[SP.ix[P.cal[i]]]), None)
                if i is not None:                                        # 最後一天剛好停牌（減資、處置）的看更早一天
                    ext = [None if v is None else v * base[i] / sc[SP.ix[P.cal[i]]] for v in vals]
            else:
                ext = vals
        if c in P.s:
            P.s[c]["c"] = list(P.s[c]["c"]) + ext
            P.cap[c] = list(P.cap[c]) + caps_add(c)
        else:
            P.s[c] = {"c": [None] * n0 + ext}
            P.cap[c] = [None] * n0 + caps_add(c)
    P.codes = sorted(P.s)


# ── 早年廣度（2004～2013；規格 arm/lab/brearlyspec.py VER 1；docs/lab_earnings_plan.md 第 14 節第 2 段） ──

class EarlyPanel:
    """官方每日行情（arm/lab/twearly.py）組成 breadth() 要的面板：cal、T、codes、s[代號]["c"]（還原收盤）、cap[代號]（當天適用的月底市值）。
    還原：每天的報酬＝收盤 ÷（收盤 − 漲跌價差）；沒有漲跌價差＝收盤 ÷ 除權息表的參考價（VER 2），再沒有＝收盤 ÷ 前一天收盤；
    前一天沒有價＝重新起算（規格第 2 點）。"""

    def __init__(self, docs: list[dict] | None = None):
        import bisect
        if docs is None:
            from . import twearly
            docs = [d for d in (store.read(twearly.KIND, n) for n in store.dates(twearly.KIND)) if d]
        cal = sorted({d for doc in docs for d in doc.get("t") or []})
        self.cal, self.T = cal, len(cal)
        self.ix = {d: i for i, d in enumerate(cal)}
        close: dict[str, list] = {}
        chg: dict[str, list] = {}
        shares: dict[str, dict] = {}
        exref: dict[tuple, float] = {}
        for doc in docs:
            for d, m in (doc.get("ex") or {}).items():
                for c, ref in m.items():
                    exref[(d, c)] = ref
            pos = [self.ix[d] for d in doc.get("t") or []]
            for c, xs in (doc.get("c") or {}).items():
                cl = close.setdefault(c, [None] * self.T)
                gl = chg.setdefault(c, [None] * self.T)
                gs = (doc.get("g") or {}).get(c) or [None] * len(xs)
                for k, i in enumerate(pos):
                    if k < len(xs) and xs[k] is not None:
                        cl[i], gl[i] = xs[k], gs[k] if k < len(gs) else None
            for d, m in (doc.get("sh") or {}).items():
                for c, n in m.items():
                    shares.setdefault(d, {})[c] = n
        last_of_month = {}
        for d in cal:                                      # 每個月最後一個交易日（規格第 3 點：月底市值）
            last_of_month[d[:7]] = d
        me = sorted(d for d in shares if last_of_month.get(d[:7]) == d)   # 上櫃行情每天都帶發行股數，只用月底那天
        self.s, self.cap = {}, {}
        for c in sorted(close):
            cl, gl = close[c], chg[c]
            adj, prev_c, prev_a = [None] * self.T, None, None
            for i in range(self.T):
                x = cl[i]
                if x is None or x <= 0:
                    prev_c = prev_a = None
                    continue
                if prev_a is None:
                    a = x
                else:
                    g = gl[i]
                    ref = x - g if g is not None else exref.get((cal[i], c))      # 沒有漲跌價差：用除權息表的參考價（VER 2）
                    r = x / ref if ref is not None and ref > 0 else x / prev_c
                    a = prev_a * r
                adj[i], prev_c, prev_a = a, x, a
            caps = {}
            for d in me:
                n = shares[d].get(c)
                px = cl[self.ix[d]] if d in self.ix else None
                if n and px:
                    caps[d] = px * n
            cd = sorted(caps)
            self.cap[c] = [None] * self.T
            for i, d in enumerate(cal):
                k = bisect.bisect_right(cd, d) - 1
                if k >= 0:
                    self.cap[c][i] = caps[cd[k]]
            self.s[c] = {"c": adj}
        self.codes = sorted(self.s)


def early_counts(P: "EarlyPanel | None" = None, cap_min: float = CAP_MIN) -> dict[str, list]:
    """早年廣度的逐日家數 {日期: [上漲, 下跌, 站上60日, 60日家數, 新高, 新低, 250日家數]}（同 heatfetch.breadth_update 的格式）。"""
    P = P or EarlyPanel()
    if not P.T:
        return {}
    b = breadth(P, cap_min)
    out = {d: [b[k][i] for k in ("adv", "dec", "above", "n60", "hi", "lo", "n250")] for i, d in enumerate(b["cal"])}
    return {d: v for d, v in out.items() if v[0] + v[1] > 0}


def splice(early: dict, now: dict) -> dict:
    """規格第 5 點：SPLICE 以前用早年、以後用現在的。"""
    from . import brearlyspec as BS
    out = {d: v for d, v in early.items() if d < BS.SPLICE}
    out.update({d: v for d, v in now.items() if d >= BS.SPLICE})
    return out


def splice_check(early: dict, now: dict) -> dict:
    """規格第 6 點：CHECK_FROM～CHECK_TO 兩邊都有的日子，比 T5、T6 的原始值（相關、平均差、最大差）；平均差超過 CHECK_MAX＝不接。"""
    import statistics as st
    from . import brearlyspec as BS

    def ind(rows: dict) -> dict:
        cal = sorted(rows)
        b = {"cal": cal, **{k: [rows[d][j] for d in cal] for j, k in enumerate(("adv", "dec", "above", "n60", "hi", "lo", "n250"))}}
        return breadth_ind(b)
    E, N = ind(early), ind(now)
    out: dict = {"from": BS.CHECK_FROM, "to": BS.CHECK_TO}
    ok = True
    for k in ("T5", "T6"):
        ds = [d for d in sorted(set(E[k]) & set(N[k])) if BS.CHECK_FROM <= d <= BS.CHECK_TO]
        if len(ds) < 20:
            out[k] = {"n": len(ds)}
            ok = False
            continue
        a, b = [E[k][d] for d in ds], [N[k][d] for d in ds]
        diff = [x - y for x, y in zip(a, b)]
        try:
            r = st.correlation(a, b)
        except st.StatisticsError:
            r = None
        out[k] = {"n": len(ds), "r": None if r is None else round(r, 3), "mean": round(st.mean(diff), 2),
                  "maxabs": round(max(abs(x) for x in diff), 2)}
        ok = ok and abs(out[k]["mean"]) <= BS.CHECK_MAX
    out["ok"] = ok
    return out

