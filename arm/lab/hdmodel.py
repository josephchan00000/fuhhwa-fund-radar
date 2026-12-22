"""籌碼雷達：高股息指數事前預測的資料層（股利、殖利率、EPS、上市櫃市值、流動性、波動）。

資料來源（`backfill_lab.py --hd`，CI 抓）：
  · `data/lab/divtw/{年}.json.gz`：證交所除權息計算結果表（上市，一年一請求）→ [除權息日, 代號, 權值+息值, 權/息,
    除權息前收盤價, 參考價]。「息」＝現金股利；「權息」只有合計值 → 有 FinMind 資料就改用它的現金部分，
    沒有才照記並標 approx；「權」＝純配股、不算現金。
  · `data/lab/fin/{代號}.json.gz`：FinMind 單季 EPS ＋ 股利政策（上櫃股、有「權息」紀錄的上市股）。

價格口徑（踩過的坑，2026-10-14）：價量序列是「官方分片（當時價、沒還原）＋缺的日子用 Yahoo（依目前股數還原）」
拼起來的。面額變更（寶雅 2026-07-30 十比一）、配股之後，同一檔在兩種來源間會差好幾倍，股利也是「當時每股」——
直接相除會算出 40%、50% 的假殖利率。這裡一律換算到「目前股數」口徑：
  · 價格：相鄰兩個有價交易日的價格比超過 1.8 倍（台股漲跌幅限制 10%）＝口徑改變，更早的價格全部換到最新口徑。
  · 股利：有除權息前收盤價（證交所表）→ 乘上「序列前一天收盤 ÷ 當時前收盤」；沒有就除以當天的口徑倍數。
"""
from __future__ import annotations

import math
import statistics
from collections import defaultdict
from datetime import date, timedelta

from . import store

def _d(s: str) -> date:
    return date.fromisoformat(s[:10])


@store.memo("v3me_tw", "v3me_tp", "v3px", "divtw", "v3div")
def _raw() -> tuple:
    from . import trades
    return trades.Raw(), {}


def then_px(R: tuple, c: str, days: list[str]) -> dict[str, float | None]:
    """這幾天當時的收盤（trades.Raw）；R＝_raw()，一個 HD 拿一次（每叫一次要檢查一千多個檔有沒有變）。兩年版、五年版各建一次 HD，算過的留著；長歷史讀完就放掉，不佔記憶體。"""
    raw, got = R
    p = got.setdefault(c, {})
    if any(d not in p for d in days):
        doc = raw.doc(c)
        ok = bool(doc and raw._meas(c)[0])
        for d in days:
            if d not in p:
                i = doc["_ix"].get(d) if ok else None
                p[d] = doc["c"][i] * raw.factor(c, d)[0] if i is not None and doc["c"][i] else None
        raw._doc.pop(c, None)
    return p


class HD:
    _r: tuple | None = None              # _raw()：當時的成交價
    _uev: dict | None = None             # epsunit.events()：股數變動

    def __init__(self, D):
        self.D = D
        tw: dict[str, list] = defaultdict(list)             # 代號 → [(除息日, 值, 類型, 前收盤)]
        for y in store.dates("divtw"):
            for r in (store.read("divtw", y) or {}).get("rows") or []:
                tw[r[1]].append((r[0], r[2], str(r[3]), r[4] if len(r) > 4 else None))
        self.eps: dict[str, dict] = {}
        fm: dict[str, list] = {}
        fin_dir = store.LAB / "fin"
        if fin_dir.exists():
            for p in fin_dir.glob("*.json.gz"):
                c = p.name.split(".json")[0]
                doc = store.read("fin", c) or {}
                if doc.get("eps"):
                    self.eps[c] = doc["eps"]
                rows = [(str(r[0])[:10], float(r[1])) for r in doc.get("div") or [] if r and r[0] and r[1]]
                if rows or doc.get("div_asof"):
                    fm[c] = rows
        self.raw: dict[str, list] = {}                         # 代號 → [(除息日, 當時每股現金股利, 前收盤或 None, approx)]
        self.approx: set[str] = set()
        # fin（FinMind）只在 2026-10-14 補過一次、不會再更新 → 之後的股利與財報接每天、每季自動更新的官方資料（2026-12-23 以前沒接：
        # 12 月的預估還在用第二季的 EPS，也少了 10 月中以後的上櫃股利）
        from . import bt3d, company, epsunit
        off = company.dividends()
        qe = bt3d.load_eps()
        un = epsunit.table()
        self.eps = {c: {**epsunit.fill(un.get(c), self.eps.get(c) or {}), **(qe.get(c) or {})} for c in set(self.eps) | set(qe)}
        for c in set(tw) | set(fm) | set(off):
            pre_by = {d: pre for d, _, _, pre in tw.get(c, []) if pre}
            if c in fm:                                         # FinMind 現金股利（上櫃、或上市有配股的）
                ev = [(d, v, pre_by.get(d), False) for d, v in fm[c]]
                ev += [(d, v, pre_by.get(d), False) for d, v, _ in off.get(c, [])
                       if v and d >= min((x for x, _ in fm[c]), default="") and not any(abs((_d(x) - _d(d)).days) <= 7 for x, _ in fm[c])]
            elif c not in tw:                                   # 上櫃、沒有 FinMind 的：官方除權息的現金欄
                ev = [(d, v, None, False) for d, v, _ in off.get(c, []) if v]
            else:
                ev = []
                cash = {d: v for d, v, t in off.get(c, []) if t == "權息"}
                for d, v, t, pre in tw.get(c, []):
                    if "權" in t and cash.get(d):
                        ev.append((d, cash[d], pre, False))
                    elif "息" in t and v:
                        ev.append((d, float(v), pre, "權" in t))
                        if "權" in t:
                            self.approx.add(c)
            self.raw[c] = sorted(set(ev), key=lambda x: x[0])
        self.iss_tw, self.iss_tp = self._issued()
        self._ser: dict = {}
        self._div: dict = {}

    def _issued(self) -> tuple[dict, dict]:
        from . import packtest as PT
        tw = tp = None
        ds = store.dates("mkt")
        for d in reversed(ds):
            doc = store.read("mkt", d) or {}
            tw = tw or (PT.issued_now(x, ds[-1], ds, lambda y: store.read("mkt", y)) if (x := doc.get("x_tw")) else None)
            tp = tp or {c: r[6] for c, r in (doc.get("q_tp") or {}).items() if r and len(r) > 6 and r[6]}
            if tw and tp:
                break
        return tw or {}, tp or {}

    # —— 價量（目前股數口徑）
    def ser(self, c: str) -> dict:
        """→ {o, c: 開／收盤(目前股數口徑), raw: 落檔的收盤, v, val, F: 口徑倍數（raw ÷ c）, A: 換算後 ÷ 當時的成交價,
        act: 當時的成交價（raw 在 Yahoo 那一段已經是換算過的，乘當時的股數要用這個）}。換算和全站同一套（packtest._conv）：
        官方減資、變更面額、配股，再接相鄰收盤差 1.8 倍以上的（表上沒有的、Yahoo 與官方口徑不同）。
        2026-12-23 以前只認 1.8 倍以上的，配股與小幅減資沒換：市值（× 最新股數）、漲幅、殖利率都偏（國揚到 9/10 的 40 日漲幅 −14% → +5%）。"""
        if c in self._ser:
            return self._ser[c]
        from . import packtest as PT
        if not hasattr(self, "_off"):
            self._off, self._ue, self._se = PT._off(self.D), PT.units(), PT.share_events()
        S = PT._series(self.D, c, self._off)
        u = PT._conv(self.D, c, S, self._ue.get(c), self._se.get(c))
        K = u.K or [1.0] * self.D.T
        A = self._then(c, S, K, u.A)
        now = lambda xs: [None if x is None else x * k for x, k in zip(xs, K)]
        self._ser[c] = {"o": now(S["o"]), "c": now(S["c"]), "raw": S["c"], "v": S["v"], "val": S["val"], "F": [1 / k for k in K],
                        "A": A, "act": [None if x is None else x * k / a for x, k, a in zip(S["c"], K, A)]}
        return self._ser[c]

    def _then(self, c: str, S: dict, K: list, A: list) -> list[float]:
        """換算後 ÷ 當時的成交價。packtest._conv 只記官方價開始以後的配股、減資；更早的日子用的是 Yahoo 已經換算過的價（換算了哪些不一定）
        → 用逐筆交易那一套（trades.Raw：月底官方收盤 ÷ Yahoo 收盤）換回當時的成交價。"""
        off0 = next((j for j in range(self.D.T) if S["c"][j] and not S["yh"][j]), self.D.T)
        js = [j for j in range(off0) if S["c"][j] and S["yh"][j]]
        self._r = self._r or _raw()
        px = then_px(self._r, c, [self.D.cal[j] for j in js]) if js else {}
        out = list(A)
        for j in js:                                                        # 兩份 Yahoo 檔下載的日子不同（6173 中間減資過）→ 用同一份的收盤
            if px.get(self.D.cal[j]):
                out[j] = S["c"][j] * K[j] / px[self.D.cal[j]]
        return out

    def mom(self, c: str, i: int | None, n: int = 40) -> float | None:
        """i 日收盤相對 n 個交易日前（目前股數口徑）。"""
        cs = self.ser(c)["c"]
        if i is None or i < n or not cs[i] or not cs[i - n]:
            return None
        return cs[i] / cs[i - n] - 1

    def _i(self, d: str) -> int | None:
        i = self.D.ix.get(d)
        if i is not None:
            return i
        k = None
        for j, x in enumerate(self.D.cal):
            if x <= d:
                k = j
            else:
                break
        return k

    def px(self, c: str, d: str) -> float | None:
        i = self._i(d)
        if i is None:
            return None
        cs = self.ser(c)["c"]
        for k in range(i, max(i - 5, -1), -1):
            if cs[k]:
                return cs[k]
        return None

    def caps(self, d: str) -> dict[str, float]:
        """d 日上市＋上櫃普通股市值（元）＝最新發行股數 × 目前股數口徑收盤（當天有成交的才算）。"""
        out = {}
        for iss in (self.iss_tw, self.iss_tp):
            for c, sh in iss.items():
                if len(c) != 4 or not c.isdigit() or c.startswith("00") or c.startswith("91"):
                    continue
                if self.D.quote(c, d):
                    p = self.px(c, d)
                    if p:
                        out[c] = p * sh
        return out

    def adv(self, c: str, i: int, n: int = 20) -> float | None:
        """近 n 日平均成交金額（元）：官方有成交金額就用、否則原始收盤 × 成交股數。"""
        s = self.ser(c)
        xs = []
        for k in range(max(i - n + 1, 0), i + 1):
            if s["val"][k]:
                xs.append(s["val"][k])
            elif s["v"][k] and s["raw"][k]:
                xs.append(s["v"][k] * s["raw"][k])
        return sum(xs) / len(xs) if xs else None

    def vol(self, c: str, i: int, n: int = 250) -> float | None:
        """近 n 日日報酬標準差年化。"""
        cs = [x for x in self.ser(c)["c"][max(i - n, 0):i + 1] if x]
        rs = [math.log(b / a) for a, b in zip(cs, cs[1:]) if a and b]
        return statistics.pstdev(rs) * math.sqrt(250) if len(rs) >= 60 else None

    # —— 股利（目前股數口徑）
    def divs(self, c: str) -> list[tuple]:
        """→ [(除息日, 目前股數口徑現金股利, approx)]。有除權息前收盤價（證交所表）→ 乘「序列前一天收盤 ÷ 當時前收盤」；
        沒有（FinMind 上櫃股）→ 乘前一天的「換算後 ÷ 當時成交價」A（股利是當時每股發的錢）。"""
        if c in self._div:
            return self._div[c]
        if self._uev is None:
            from . import epsunit
            self._uev = epsunit.events()
        s, ev = self.ser(c), self._uev.get(c) or []
        out = []
        for d, v, pre, ap in self.raw.get(c, []):
            i = self._i((_d(d) - timedelta(days=1)).isoformat())
            f = math.prod(k for ex, k, _ in ev if ex >= d)                  # 價格序列開始以前的股利：之後每一件配股、減資的倍數
            if i is not None:
                k = next((k for k in range(i, max(i - 5, -1), -1) if s["c"][k]), None)
                if k is not None:
                    f = s["c"][k] / pre if pre else s["A"][k]
                    if not 0.005 < f < 50:
                        f = 1.0
            out.append((d, v * f, ap))
        self._div[c] = out
        return out

    def cash_between(self, c: str, d0: str, d1: str) -> float:
        """除息日落在 (d0, d1] 的現金股利合計（目前股數口徑）。"""
        return sum(v for d, v, _ in self.divs(c) if d0 < d <= d1)

    def ttm(self, c: str, d: str, days: int = 365) -> float:
        return self.cash_between(c, (_d(d) - timedelta(days=days)).isoformat(), d)

    def n_pay(self, c: str, d: str, days: int = 365) -> int:
        d0 = (_d(d) - timedelta(days=days)).isoformat()
        return sum(1 for x, _, _ in self.divs(c) if d0 < x <= d)

    def yld(self, c: str, d: str, days: int = 365) -> float | None:
        p = self.px(c, d)
        return self.ttm(c, d, days) / p if p else None

    # —— EPS
    def eps_ttm(self, c: str, d: str) -> float | None:
        """d 之前已到季底的最近四季 EPS 合計（不管財報公布時間——呼叫端自行確認可得性）。"""
        e = self.eps.get(c) or {}
        qs = sorted(k for k in e if k <= d)[-4:]
        return sum(e[k] for k in qs) if len(qs) == 4 else None
