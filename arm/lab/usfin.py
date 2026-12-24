"""美股個股卡的季報（docs/lab_review_plan.md 第 4 節 (b)(c)）：配置頁美股會出現的股票（手上的、要買的、名單前 20 名），
每一季的營收、毛利、營業利益、淨利、EPS、股東權益，以及流通股數——都是 SEC 第一次公布的數字（資料分支 secfin 存的那一份）。

每週六資料分支的 SEC 財報更新以後跑（.github/workflows/ussx_weekly.yml：USSX_DIR 指到資料分支），寫 data/lab/ussx_fin.json 進 main；
每天建頁時 uscardpage 讀它，配上每天的股價算成長、三率、ROE、本益比、淨值比（只是描述這家公司，不參與選股）。

單季的算法和選股用的同一套（ussxfeat.sec_quarters、first_filed：第四季＝全年 − 前三季，營收取最早公布的項目），
所以第四季的 EPS 是全年減前三季，可能和公司公布的第四季 EPS 差一點。

同產業比較（第 4 節 (e)）：GICS 細產業（維基百科的 S&P 500／400／600 成分股表，約 1,500 家，每週六抓一次 → data/lab/ussx_gics.json；
那斯達克篩選器的分類太粗、常歸錯，例：煉油公司被歸到天然氣配送、液化石油氣運輸和郵輪公司同一類，不用），同一個細產業裡市值最接近的
幾家（市值＝資料分支篩選器）配上它們自己的 SEC 季報算最新一季營收年增、近四季營益率、近四季 ROE、本益比（市值 ÷ 近四季淨利）、
近一年股價漲跌（資料分支的日線）。不在 S&P 1500 的公司沒有分類，不比。

data/lab/ussx_gics.json：{"d": 抓的日期, "s": {代號: [指數（500／400／600）, GICS 大類, GICS 細產業, 公司名]}}（某一頁抓不到就沿用那一頁舊的）

data/lab/ussx_fin.json：
  {"ver", "made": 台北日期, "sec": 資料分支 SEC 財報抓的日期, "scr": 市值算到哪天（篩選器推到最近收盤）, "gics": GICS 的日期, "codes": [這一批], "names": {代號: 公司名},
   "rs": {"d": 哪一週, "s": {代號: 強度 1～99（勝過幾 % 的美股；和選股名單同一個算法，strength）}}（VER 4）,
   "s": {代號: {"q": [[季底, 公布日, 營收, 毛利, 營業利益, 淨利, EPS, 股東權益, 去年同季營收, 去年同季淨利, 去年同季 EPS, 稅前淨利, 特別股]]
                     （金額單位百萬美元；沒有＝null；依季底排；去年同季＝那一季自己的財報裡寫的，VER 3；稅前淨利、特別股 VER 4）,
               "sd": EPS 換算到哪一天的股數（分割）,
               "cap": [市值（億美元，篩選器）, 哪天]（只有申報封面沒有合計股數的公司：Alphabet、波克夏這種好幾種股票的）,
               "ads": 一股存託憑證等於幾股（ADS 表；q 的 EPS 已經換算成一股存託憑證的）,
               "sh": [[日期, 公布日, 流通股數（百萬股）]],
               "peer": {"ind": GICS 細產業, "sec": GICS 大類, "n": 同細產業的家數（S&P 1500 裡）, "rk": 這一檔的市值名次,
                        "near": [併在一起比的鄰近細產業], "x": 1＝產業是這裡歸的（GICS_X；兩個都有才放）,
                        "rows": [[代號, 市值（億美元）, 最新一季營收年增, 近四季營益率, 近四季 ROE, 本益比, 近一年股價漲跌, 近四季稅前淨利率]]}}}}
"""
from __future__ import annotations

import json
from pathlib import Path

from .. import fileio
from .. import fund_intro as FI
from . import ussxspec as X

ROOT = Path(__file__).resolve().parents[2]
FIN = ROOT / "data" / "lab" / "ussx_fin.json"
GICS = ROOT / "data" / "lab" / "ussx_gics.json"
VER = 4
EPS = "EarningsPerShareDiluted"
ADS = {"ONC": 13}      # 美國掛牌的一股（存託憑證）等於幾股普通股；申報的每股獲利、股數是普通股的
CAP_TOL = 1.3          # 股數 × 收盤和篩選器的市值差幾倍以上＝股數不能用（好幾種股票、存託憑證）
FRESH_D = 200         # 最近一季的季底超過幾天前＝停住的，不當最近一季（年報最晚的公司季底後約 120 天公布下一季以前最舊約 180 天）
WIKI = {"500": "https://en.wikipedia.org/wiki/List_of_S%26P_500_companies",
        "400": "https://en.wikipedia.org/wiki/List_of_S%26P_400_companies",
        "600": "https://en.wikipedia.org/wiki/List_of_S%26P_600_companies"}
WIKI_MIN = {"500": 450, "400": 350, "600": 500}          # 一頁解析到的家數少於這個＝表格改版，沿用舊的
NQ = 28              # 留近幾季（本益比和自己過去 5 年比：每一天要近四季 EPS → 20 季＋3 季，多留一年）
LIST_N = 20          # 名單前幾名也算（配置頁每週只列前 5 名，但名單一週內不會變；多算幾檔省得換人時缺）
PEER_N = 6           # 同產業比較列幾家（含這一檔）：同細產業裡市值最接近的 5 家
PEER_MIN = 3         # 同細產業（含這一檔）有季報的不到幾家就不比
# 不在 S&P 500／400／600、但有卡片的公司：照業務歸到 GICS 細產業（這裡自己歸的，卡片上寫明）。之後進了成分股表就用表上的。
GICS_X = {"SPCX": ("Industrials", "Aerospace & Defense"), "ESLT": ("Industrials", "Aerospace & Defense"), "SPOT": ("Communication Services", "Movies & Entertainment"),
          "FROG": ("Information Technology", "Systems Software"), "RBRK": ("Information Technology", "Systems Software"), "ZS": ("Information Technology", "Systems Software"),
          "NTSK": ("Information Technology", "Systems Software"), "SHOP": ("Information Technology", "Internet Services & Infrastructure"),
          "SNOW": ("Information Technology", "Internet Services & Infrastructure"), "NET": ("Information Technology", "Internet Services & Infrastructure"),
          "U": ("Information Technology", "Application Software"), "CBRS": ("Information Technology", "Semiconductors"), "TWST": ("Health Care", "Life Sciences Tools & Services"),
          "NTRA": ("Health Care", "Biotechnology"), "ETON": ("Health Care", "Pharmaceuticals"), "MGNI": ("Communication Services", "Advertising"),
          "RBLX": ("Communication Services", "Interactive Home Entertainment"), "LADR": ("Financials", "Mortgage REITs"), "EQH": ("Financials", "Diversified Financial Services"),
          "SN": ("Consumer Discretionary", "Household Appliances")}
# 成分股表裡只有一兩家的細產業，和鄰近的併在一起比
GICS_NEAR = {"Copper": ("Diversified Metals & Mining", "Aluminum", "Gold", "Silver"), "Interactive Home Entertainment": ("Interactive Media & Services",),
             "Diversified Financial Services": ("Life & Health Insurance", "Multi-line Insurance"), "Household Appliances": ("Housewares & Specialties", "Home Furnishings", "Consumer Electronics")}


def _m(v) -> float | None:
    return None if v is None else round(float(v) / 1e6, 3)


def real_split(r: float) -> bool:
    """Yahoo 的「分割」是不是真的分割（2:1、3:2、1:10…）；分拆子公司也會記成 1.046、1.973 這種倍數，那不改股數。"""
    if not r or r <= 0:
        return False
    x = r if r >= 1 else 1 / r
    return x > 1.05 and any(abs(x * k - round(x * k)) < 1e-6 for k in (1, 2, 3, 4, 5))


def split_after(spl: list | None, fd: str, to: str = "9999") -> float:
    """fd 之後（到 to 為止）的分割倍數：之後的股價都已經換算成分割後，那天公布的 EPS、股數要跟著換算。"""
    f = 1.0
    for d, r in spl or []:
        if fd < d <= to and real_split(r):
            f *= float(r)
    return f


def _q4_eps(q: list, derived: set, cov=None, avg=None) -> None:
    """減出來的第四季 EPS（全年 − 前三季）在股數大變的那一年不對（CHYM 2025 年上市：那一季虧錢、減出來卻是 +0.83）：
    和「(淨利 − 特別股股利) ÷ 申報封面的股數」差太多（0.05 元、25%）才改用後者。特別股股利＝前後三季「淨利 − EPS × 股數」的中位數
    （COHR、RITM、NLY 有特別股：不扣的話會把對的改成錯的）。cov(季底)＝封面股數（百萬股）；沒有封面股數、或用它算其他季也對不上的
    （封面只列其中一種股票）才退回「淨利 ÷ 前後一季的股數」。avg(季底)＝那一季的平均稀釋後股數（百萬股；全年 × 4 − 前三季）：
    用它算出來和減出來的差不多就不改——季底之後才併購發新股的（AVAV 2025/4），封面股數已經是併購後的，會把對的 0.59 改成 0.45。
    q＝summary 的列，原地改；derived＝第四季是減出來的季底。"""
    import statistics as st
    cov, avg = cov or (lambda e: None), avg or (lambda e: None)
    pfd = (lambda i: [a - b * n for x in q[max(0, i - 3):i] if (a := x[5]) is not None and (b := x[6]) is not None and (n := avg(x[0]))])
    for i, r in enumerate(q):
        if r[6] is None and r[5] is not None and (a4 := avg(r[0])):      # 沒有那一季的 EPS（FCX 年報沒有申報稀釋後 EPS）：淨利 ÷ 平均稀釋後股數
            pf = pfd(i)
            r[6] = round((r[5] - (st.median(pf) if len(pf) == 3 else 0.0)) / a4, 4)
            continue
        if r[0] not in derived or r[6] is None or r[5] is None:
            continue
        est, s1 = None, cov(r[0])
        nb = [(x[5], x[6], n) for x in q[max(0, i - 3):i] + q[i + 1:i + 4] if x[5] is not None and x[6] is not None and (n := cov(x[0]))]
        if a4 := avg(r[0]):
            pf = pfd(i)
            e4 = (r[5] - (st.median(pf) if len(pf) == 3 else 0.0)) / a4
            if abs(r[6] - e4) <= max(0.05, 0.25 * abs(e4)):
                continue
        if s1 and len(nb) >= 3:
            p = st.median(a - e * n for a, e, n in nb)
            if st.median(abs((a - p) / n - e) for a, e, n in nb) <= max(0.05, 0.15 * st.median(abs(e) for _, e, _ in nb)):
                s0 = cov(q[i - 1][0]) if i else None
                est = (r[5] - p) / ((s0 + s1) / 2 if s0 else s1)
        if est is None:
            sh = [x[5] / x[6] for x in (q[i - 1] if i else None, q[i + 1] if i + 1 < len(q) else None) if x and x[5] and x[6] and x[5] / x[6] > 0]
            if not sh:
                continue
            est = r[5] / (sum(sh) / len(sh))
        if abs(r[6] - est) > max(0.05, 0.25 * abs(est)):
            r[6] = round(est, 4)


def _fy_left(rows: list | None, q: dict) -> None:
    """有全年、沒有單季也沒有前三季合計的（FCX、ETON 的第四季 EPS）：第四季＝全年 − 前三季各自的合計；q＝{季底: (數值, 公布日)}，原地補。"""
    for s, e, v, fd, *_ in rows or []:
        if not s or e in q or not X.SEC_FY_DAYS[0] <= (_d(e) - _d(s)).days <= X.SEC_FY_DAYS[1]:
            continue
        a = sorted(k for k in q if s < k < e and 60 <= (_d(e) - _d(k)).days <= 300)
        if len(a) == 3 and 60 <= (_d(e) - _d(a[-1])).days <= 120 and (_d(a[-1]) - _d(a[0])).days <= 200:
            q[e] = (v - sum(q[k][0] for k in a), max(fd, *(q[k][1] for k in a)))


def _single(rows: list | None) -> dict:
    """只取三個月的那幾列（平均股數、每股獲利不能用全年減前三季）→ {季底: (數值, 最早公布日)}。"""
    out: dict = {}
    for s, e, v, fd, *_ in rows or []:
        if s and X.SEC_Q_DAYS[0] <= (_d(e) - _d(s)).days <= X.SEC_Q_DAYS[1] and (e not in out or fd < out[e][1]):
            out[e] = (v, fd)
    return out


PT_TAGS = ("IncomeLossFromContinuingOperationsBeforeIncomeTaxesExtraordinaryItemsNoncontrollingInterest",
           "IncomeLossFromContinuingOperationsBeforeIncomeTaxesMinorityInterestAndIncomeLossFromEquityMethodInvestments")
PREF_TAGS = ("PreferredStockValue", "PreferredStockValueOutstanding", "PreferredStockIncludingAdditionalPaidInCapital")
DSH = "WeightedAverageNumberOfDilutedSharesOutstanding"
EQ_ALL, EQ_NCI = "StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest", "MinorityInterest"


def _avg_sh(x: dict, spl: list | None, day: str | None):
    """→ avg(季底)：那一季的平均稀釋後股數（百萬股，換算成 day 那天的）；第四季＝全年 × 4 − 前三季（減出來離前一季差一倍以上的不用）。"""
    rows = [[r[0], r[1], r[2] * split_after(spl, r[3], day or "9999"), *r[3:]] for r in x.get(DSH) or []]
    one = {e: v for e, (v, _) in _single(rows).items()}
    for s, e, v, *_ in rows:
        if s and e not in one and X.SEC_FY_DAYS[0] <= (_d(e) - _d(s)).days <= X.SEC_FY_DAYS[1]:
            a = sorted(k for k in one if s < k < e)
            if len(a) == 3 and 0.5 < (n := 4 * v - sum(one[k] for k in a)) / one[a[-1]] < 2:
                one[e] = n
    return lambda e: (lambda v: v / 1e6 if v else None)(one.get(e))


def _extra(Q: dict, f: dict, x: dict, spl: list | None, day: str | None) -> dict:
    """secfin.CARD_TAGS 的項目 → 補進 Q（選股用的那幾個項目沒有的季才補）；回 {"pt": 稅前淨利}（docs/lab_uscard80_plan.md 第 8 節）。
    股東權益＝含少數股權的合計 − 少數股權；淨利＝歸屬普通股東的、再來是含少數股權的；稅前淨利＝申報的，沒有就淨利 ＋ 所得稅。"""
    from . import ussxfeat as F
    XQ = F.sec_quarters(x)
    for t, rows in x.items():
        if t in XQ:
            _fy_left(rows, XQ[t])
    fill = (lambda tag, d: Q.setdefault(tag, {}).update({e: v for e, v in d.items() if F._near_o(F._ko(Q.get(tag) or {}), _d(e).toordinal(), X.SEC_TOL_D) is None}))
    nci = XQ.get(EQ_NCI) or {}
    eq = {}
    for e, (v, fd) in (XQ.get(EQ_ALL) or {}).items():
        k = max((d for d in nci if d <= e), default=None)      # 那一季沒有列少數股權：照最近一次的（0 或很小才用）
        m = 0.0 if k is None else nci[k][0]
        if k is None or k == e or abs(m) <= 0.02 * abs(v):
            eq[e] = (v - m, fd)
    fill("StockholdersEquity", eq)
    for t in ("NetIncomeLossAvailableToCommonStockholdersBasic", "ProfitLoss"):
        if t == "ProfitLoss" and any(abs(v[0]) > 0.02 * abs((XQ.get(EQ_ALL) or {}).get(d, (0,))[0]) for d, v in nci.items() if d >= "2023"):
            continue                                           # 少數股權占 2% 以上的：含少數股權的淨利不是股東的
        fill("NetIncomeLoss", XQ.get(t) or {})
    ep: dict = {}
    for t in ("EarningsPerShareBasicAndDiluted", "EarningsPerShareBasic"):
        rows = x.get(t) or []
        rows = [[r[0], r[1], r[2] / split_after(spl, r[3], day or "9999"), *r[3:]] for r in rows]
        one = _single(rows)
        _fy_left(rows, one)
        for e, v in one.items():
            ep.setdefault(e, v)
    fill(EPS, ep)
    pt: dict = {}
    for t in PT_TAGS:
        for e, v in (XQ.get(t) or {}).items():
            pt.setdefault(e, v)
    tax, pl = XQ.get("IncomeTaxExpenseBenefit") or {}, XQ.get("ProfitLoss") or {}
    for e, (v, fd) in tax.items():
        n = pl.get(e) or (Q.get("NetIncomeLoss") or {}).get(e)
        if e not in pt and n:
            pt[e] = (n[0] + v, max(fd, n[1]))
    pref: dict = {}
    for t in PREF_TAGS:                                        # 特別股（銀行、不動產投資信託）：每股淨值要扣掉
        for e, v in (XQ.get(t) or {}).items():
            pref.setdefault(e, v)
    return {"pt": pt, "pref": pref}


def summary(doc: dict, spl: list | None = None, day: str | None = None, x: dict | None = None) -> dict | None:
    """一家公司的 secfin 存檔 → {"q": [...], "sh": [...], "sd"}（見檔頭）；營收、淨利、EPS 都沒有＝None。
    spl＝這家的分割（日線的）、day＝日線最後一天：EPS 先換算成 day 那天的股數再算單季——分割那一年的第四季＝全年（分割後）− 前三季（分割前），
    不換算會是錯的（ANET 2024 第四季算成 −4.18）。day 存在 "sd"，之後再有分割頁面自己接著換算。
    公司申報時把 EPS 寫成一千倍的（BE 2025 第三季寫 −100，應為 −0.10；和自己其他季差一百倍以上）改回來。
    x＝secfin.CARD_TAGS 的項目（card_facts）：補股東權益、稅前淨利…（_extra）。"""
    from . import earnusdata as ED
    from . import ussxfeat as F
    f = dict((doc or {}).get("f") or {})
    if x and (top := max((r[3] for v in f.values() for r in v), default=None)):      # 補充是當天抓的、比每週那一份新：這幾天才公布的那一季只有淨利沒有營收（PAYX 12/22）＝等下一次一起
        x = {t: v for t, rows in x.items() if (v := [r for r in rows if r[3] <= top])}
    if spl and f.get(EPS):
        f[EPS] = [[r[0], r[1], r[2] / split_after(spl, r[3], day or "9999"), *r[3:]] for r in f[EPS]]
    if f.get(EPS):
        near = (lambda r: sorted(abs(x[2]) for x in f[EPS] if x[2] and abs((_d(x[1]) - _d(r[1])).days) <= 800))
        md = (lambda v: v[len(v) // 2] if len(v) >= 8 else None)
        f[EPS] = [[*r[:2], r[2] / 1000, *r[3:]] if abs(r[2]) >= 20 and (m := md(near(r))) and abs(r[2]) > 100 * m else r for r in f[EPS]]
    Q = F.sec_quarters(f)
    for t in ("NetIncomeLoss", EPS, "OperatingIncomeLoss", *X.REV_TAGS, *X.COST_TAGS, "GrossProfit"):
        if t in Q:
            _fy_left(f[t], Q[t])
    E = _extra(Q, f, x, spl, day) if x else {"pt": {}, "pref": {}}
    rev = F.first_filed(Q, X.REV_TAGS, X.REV_EXTRA)
    base = {"rev": rev, "ni": Q.get("NetIncomeLoss") or {}, "eps": Q.get(EPS) or {}}
    ends: dict[str, str] = {}                                  # 季底 → 第一次公布的日子；營收的項目換了名字，淨利、EPS 還有的那幾季也要列
    for d in base.values():
        for e, (_, fd) in d.items():
            k = next((x for x in ends if abs((_d(x) - _d(e)).days) <= X.SEC_TOL_D), e)
            ends[k] = min(ends.get(k, fd), fd)
    if not ends:
        return None
    cost = F.first_filed(Q, X.COST_TAGS)
    gp = dict(Q.get("GrossProfit") or {})
    for e, (r, fd) in rev.items():
        if e not in gp and e in cost:
            gp[e] = (r - cost[e][0], max(fd, cost[e][1]))
    M = {"rev": rev, "gp": gp, "oi": Q.get("OperatingIncomeLoss") or {}, "ni": base["ni"], "eps": base["eps"], "eq": Q.get("StockholdersEquity") or {}, "pt": E["pt"], "pref": E["pref"]}
    K = {k: F._ko(d) for k, d in M.items()}
    own = {t: ED._own(f[t]) for t in (*X.REV_TAGS, "NetIncomeLoss", EPS) if f.get(t)}

    def val(k: str, e: str):
        d = M[k]
        if e in d:
            return d[e][0]
        kk = F._near_o(K[k], _d(e).toordinal(), X.SEC_TOL_D)
        return d[kk][0] if kk is not None else None

    def ly(tags, e: str, v):
        """去年同季：那一季自己的財報裡寫的（公司重編過的話，這一季和去年同季要用同一個口徑比）。數字對得上那一季的才用。"""
        for t in tags if v is not None else ():
            for e1, (v1, l1) in (own.get(t) or {}).items():
                if l1 is not None and abs((_d(e1) - _d(e)).days) <= X.SEC_TOL_D and abs(v1 - v) <= 1e-6 * max(1.0, abs(v)):
                    return l1
        return None

    q = []
    for e in sorted(ends)[-NQ:]:
        r, n, eps = val("rev", e), val("ni", e), val("eps", e)
        p = ly((EPS,), e, eps)
        q.append([e, ends[e], _m(r), _m(val("gp", e)), _m(val("oi", e)), _m(n), None if eps is None else round(float(eps), 4), _m(val("eq", e)),
                  _m(ly(X.REV_TAGS, e, r)), _m(ly(("NetIncomeLoss",), e, n)), None if p is None else round(float(p), 4), _m(val("pt", e)), _m(val("pref", e))])
    one = {r[1] for r in f.get(EPS) or [] if r[0] and X.SEC_Q_DAYS[0] <= (_d(r[1]) - _d(r[0])).days <= X.SEC_Q_DAYS[1]}
    sh = sorted([e, fd, _m(v)] for e, (v, fd) in (Q.get("EntityCommonStockSharesOutstanding") or {}).items() if v)

    def cov(e: str):                                           # 季底後最近一份申報封面的股數（換算成 day 那天）
        s = min((x for x in sh if abs((_d(x[0]) - _d(e)).days) <= 75), key=lambda x: abs((_d(x[0]) - _d(e)).days), default=None)
        return s[2] * split_after(spl, s[1], day or "9999") if s else None

    _q4_eps(q, {r[0] for r in q} - one, cov, _avg_sh(x, spl, day) if x else None)
    return {"q": q, "sh": sh[-NQ:], "sd": day or ""}


def fresh(q: list | None, day: str) -> bool:
    """最近一季是不是還算新（季底到 day 不超過 FRESH_D 天）；公司換了申報項目，抓得到的會停在好幾年前，那種不能當成最近一季。"""
    return bool(q) and (_d(day) - _d(q[-1][0])).days <= FRESH_D


# ── 單季數字的共用算法（uscardpage 也用） ─────────────────────────────────────────

def _d(x: str):
    from datetime import date
    return date.fromisoformat(x)


PT, PREF = 11, 12                                              # 稅前淨利、特別股在第幾欄（VER 4）
LY = {2: 8, 5: 9, 6: 10}                                       # 營收、淨利、EPS → 去年同季在第幾欄（VER 3）


def yoy(q: list, k: int, i: int, pos_only: bool = True) -> float | None:
    """第 i 季的第 k 欄比去年同一季（那一季自己的財報裡寫的去年同季；沒有才找季底差 350～380 天的那一季）；去年那一季要是正的。"""
    e = _d(q[i][0])
    if k in LY and len(q[i]) > LY[k] and q[i][LY[k]] is not None:
        a, b = q[i][k], q[i][LY[k]]
        return None if a is None or b == 0 or (pos_only and b <= 0) else a / b - 1
    for j in range(i - 1, max(-1, i - 7), -1):
        n = (e - _d(q[j][0])).days
        if 350 <= n <= 380:
            a, b = q[i][k], q[j][k]
            if a is None or b is None or (pos_only and b <= 0) or b == 0:
                return None
            return a / b - 1
        if n > 380:
            break
    return None


def four(q: list, i: int) -> list[int] | None:
    """第 i 季往前連續四季（第一季和第四季的季底差 250～300 天）的位置。"""
    if i < 3:
        return None
    n = (_d(q[i][0]) - _d(q[i - 3][0])).days
    return [i - 3, i - 2, i - 1, i] if 250 <= n <= 300 else None


def ttm(q: list, i: int, k: int) -> float | None:
    """第 i 季往前連續四季第 k 欄的合計（有一季沒有＝None）。"""
    ix = four(q, i)
    if not ix:
        return None
    xs = [q[j][k] if k < len(q[j]) else None for j in ix]
    return None if None in xs else sum(xs)


def roe(q: list, i: int) -> float | None:
    """近四季淨利 ÷ 期初期末股東權益的平均（期初＝四季以前那一季的季底；和選股的近四季 ROE 同一個算法）。"""
    ni = ttm(q, i, 5)
    if ni is None or i < 4:
        return None
    e0, e1 = q[i][7], q[i - 4][7]
    if not e0 or not e1 or e0 <= 0 or e1 <= 0:
        return None
    return ni / ((e0 + e1) / 2)


def peer_row(code: str, F: dict | None, cap: float | None, px: dict | None) -> list:
    """同產業比較的一列：[代號, 市值（億美元）, 最新一季營收年增, 近四季營益率, 近四季 ROE, 本益比, 近一年股價漲跌, 近四季稅前淨利率]。
    最近一季停在很久以前的（公司換了申報項目）＝財報那幾欄空白，不拿舊的充數。"""
    q = (F or {}).get("q") or []
    if q and (px or {}).get("d") and not fresh(q, px["d"][-1]):
        q = []
    i = len(q) - 1
    g = om = r = pe = pm = None
    if q:
        g = yoy(q, 2, i)
        rv, oi, ni, pt = ttm(q, i, 2), ttm(q, i, 4), ttm(q, i, 5), ttm(q, i, PT)
        om = oi / rv if rv and oi is not None and rv > 0 else None
        pm = pt / rv if rv and pt is not None and rv > 0 else None
        r = roe(q, i)
        pe = cap / (ni * 1e6) if cap and ni and ni > 0 else None
    r1 = None
    ds, cs = (px or {}).get("d") or [], (px or {}).get("c") or []
    if ds:
        from datetime import timedelta
        t = (_d(ds[-1]) - timedelta(days=365)).isoformat()
        k = max((j for j, d in enumerate(ds) if d <= t), default=None)
        if k is not None and cs[k] > 0:
            r1 = cs[-1] / cs[k] - 1
    rd = (lambda x, n=4: None if x is None else round(x, n))
    return [code, None if cap is None else round(cap / 1e8, 1), rd(g), rd(om), rd(r), rd(pe, 1), rd(r1), rd(pm)]


def fresh_caps(scr: dict, day: str | None, keys, px_of) -> tuple[dict, str | None]:
    """篩選器的市值推到最近的收盤：市值 × 最近收盤 ÷ 篩選器那天的收盤（日線已還原分割，股數變動在一兩週內可以不計）。
    那斯達克網站會好幾天連不上（2026-12-17 起），不推的話同業比較的市值就停在上一次。回（新的 scr, 市值算到哪天）。"""
    if not day:
        return scr, day
    out, last = dict(scr), day
    for k in keys:
        r = scr.get(k) or []
        s = px_of(k) if len(r) > 5 and r[5] else None
        ds, cs = (s or {}).get("d") or [], (s or {}).get("c") or []
        i = max((j for j, d in enumerate(ds) if d <= day), default=None)
        if i is None or not cs[i] or not cs[-1] or (_d(day) - _d(ds[i])).days > 7:
            continue
        out[k] = list(r[:5]) + [r[5] * cs[-1] / cs[i]] + list(r[6:])
        last = max(last, ds[-1])
    return out, last


def scr_day(scr: dict, day: str | None, keys, sec_of, px_of) -> str | None:
    """篩選器的市值其實是哪一天收盤的：市值 ÷ 申報封面的股數＝股價，看對到最近 8 個交易日的哪一天，取最多家對到的那天。
    （那斯達克會慢一兩天：2026-12-13 存的是 12/10 收盤，照存檔日往後推會少算一天的漲跌。）對得到的不到 5 家＝照存檔日。"""
    from collections import Counter
    n: Counter = Counter()
    for k in keys:
        r = scr.get(k) or []
        sh = ((sec_of(k) or {}).get("sh") or []) if day and len(r) > 5 and r[5] else []
        p = px_of(k) if sh and fresh([sh[-1]], day) else None
        if not p or not p.get("d"):
            continue
        v = r[5] / (sh[-1][2] * 1e6 * split_after(p.get("spl"), sh[-1][1]))
        ix = [i for i, d in enumerate(p["d"]) if d <= day][-8:]
        j = min(ix, key=lambda i: abs(p["c"][i] / v - 1), default=None)
        if j is not None and abs(p["c"][j] / v - 1) < 0.004:
            n[p["d"][j]] += 1
    return n.most_common(1)[0][0] if sum(n.values()) >= 5 else day


def share_caps(scr: dict, day: str | None, keys, sec_of, px_of) -> dict:
    """市值改用「申報封面的股數 × 收盤」（和卡片「估值」同一個算法，同一家公司不會寫出兩個市值）；和篩選器差三成以上的
    （一股存託憑證等於好幾股、有好幾種股票的公司）、封面沒有新的股數的，照篩選器。"""
    out = dict(scr)
    for k in keys:
        r = scr.get(k) or []
        sh = ((sec_of(k) or {}).get("sh") or []) if day and len(r) > 5 and r[5] else []
        p = px_of(k) if sh and fresh([sh[-1]], day) else None
        if p and p.get("c"):
            c = p["c"][-1] * sh[-1][2] * 1e6 * split_after(p.get("spl"), sh[-1][1])
            if 1 / CAP_TOL < c / r[5] < CAP_TOL:
                out[k] = list(r[:5]) + [c] + list(r[6:])
    return out


def peers(code: str, gics: dict, scr: dict, sec_of, px_of) -> dict | None:
    """同 GICS 細產業裡市值最接近的幾家（含這一檔；市值＝篩選器，推到最近收盤，見 fresh_caps）。sec_of(代號) → summary；px_of(代號) → 日線。"""
    import math
    g = gics.get(code)
    if not g:
        return None

    def cap_of(k):                                             # 篩選器沒有的（CBOE 在自家交易所掛牌）：封面股數 × 最近收盤
        r = scr.get(k) or []
        if len(r) > 5 and r[5]:
            return r[5]
        p, sh = px_of(k) or {}, (sec_of(k) or {}).get("sh") or []
        if not p.get("c") or not sh or not fresh([sh[-1]], p["d"][-1]):
            return None
        return p["c"][-1] * sh[-1][2] * 1e6 * split_after(p.get("spl"), sh[-1][1])

    me = [None] * 5 + [cap_of(code)]
    if not me[5]:
        return None
    sub = g[2]
    subs = (sub, *GICS_NEAR.get(sub, ()))
    import re
    base = (lambda k: re.sub(r"\s*\(Class.*\)$", "", str((gics.get(k) or [""] * 4)[3] or k)))
    grp = [(k, cap_of(k)) for k, v in gics.items() if v[2] in subs and (k == code or base(k) != base(code))]      # GOOGL 的同業不列 GOOG
    seen = {base(code)}
    grp = [x for x in sorted(grp, key=lambda x: (x[0] != code, -(x[1] or 0))) if x[0] == code or not (base(x[0]) in seen or seen.add(base(x[0])))]
    grp = [(k, c) for k, c in grp if c]
    grp.sort(key=lambda x: -x[1])
    rk = next((i + 1 for i, (k, _) in enumerate(grp) if k == code), None)
    lc = math.log(me[5])
    cand = sorted((x for x in grp if x[0] != code), key=lambda x: abs(math.log(x[1]) - lc))
    rows = [peer_row(code, sec_of(code), me[5], px_of(code))]
    for k, cap in cand:
        if len(rows) >= PEER_N:
            break
        F, p = sec_of(k), px_of(k) or {}
        if F and F.get("q") and (not p.get("d") or fresh(F["q"], p["d"][-1])):      # 財報停在很久以前的（花旗 2026 年起 SEC 沒有它的季報）不列
            rows.append(peer_row(k, F, cap, p))
    if len(rows) < PEER_MIN:
        return None
    rows.sort(key=lambda x: -(x[1] or 0))
    out = {"ind": sub, "sec": g[1], "n": len(grp), "rk": rk, "rows": rows}
    if nx := sum(1 for k, _ in grp if (gics.get(k) or [""])[0] == "x"):
        out["nx"] = nx                                         # n 裡面有幾家不在 S&P 1500（GICS_X）
    if len(subs) > 1:
        out["near"] = [x for x in subs[1:] if any(gics.get(k, [None] * 3)[2] == x for k, _ in grp)]
    if g[0] == "x":
        out["x"] = 1                                           # 產業是這裡歸的（GICS_X）
    return out


# ── GICS 細產業（維基百科；只在 CI，本容器擋 wikipedia） ─────────────────────────────

def _cell(x: str) -> str:
    import html as H
    import re
    x = re.sub(r"<sup[^>]*>.*?</sup>", "", x, flags=re.S)
    return re.sub(r"\s+", " ", H.unescape(re.sub(r"<[^>]+>", "", x))).strip()


def parse_wiki(html: str) -> dict[str, list]:
    """維基百科 S&P 成分股頁 → {代號（Yahoo 寫法）: [GICS 大類, GICS 細產業, 公司名]}。用表頭找欄位（Symbol／Ticker、Security／Company、
    GICS Sector、GICS Sub-Industry），找第一個有這幾欄的表格。"""
    import re
    for t in re.findall(r"<table[^>]*>.*?</table>", html or "", re.S):
        rows = re.findall(r"<tr[^>]*>(.*?)</tr>", t, re.S)
        if not rows:
            continue
        hd = [_cell(x).lower() for x in re.findall(r"<th[^>]*>(.*?)</th>", rows[0], re.S)]
        col = lambda *ws: next((i for i, h in enumerate(hd) if any(w in h for w in ws)), None)
        ci, cn, cs, cu = col("symbol", "ticker"), col("security", "company"), col("gics sector"), col("sub-industry", "sub industry")
        if None in (ci, cs, cu):
            continue
        out = {}
        for r in rows[1:]:
            cells = [_cell(x) for x in re.findall(r"<t[dh][^>]*>(.*?)</t[dh]>", r, re.S)]
            if len(cells) <= max(ci, cs, cu):
                continue
            sym = cells[ci].upper().replace(".", "-").replace("/", "-")
            if re.match(r"^[A-Z][A-Z\-]{0,6}$", sym) and cells[cu]:
                out[sym] = [cells[cs], cells[cu], cells[cn] if cn is not None and cn < len(cells) else ""]
        if out:
            return out
    return {}


def load_gics(path: Path | None = None) -> dict:
    try:
        return json.loads((path or GICS).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def update_gics(fetch=None, path: Path | None = None, today: str | None = None) -> dict:
    """三頁各抓一次；解析到的家數夠才換掉那一頁的舊資料。回 {"500": 家數或錯誤, ...}；有變才寫檔。fetch(url) → HTML 文字。"""
    from .heatfetch import BROWSER, _get
    fetch = fetch or (lambda u: _get(u, timeout=90, headers=BROWSER).decode("utf-8", "replace"))
    old = load_gics(path)
    cur = {k: v for k, v in (old.get("s") or {}).items()}
    st = {}
    for ix, url in WIKI.items():
        try:
            got = parse_wiki(fetch(url))
        except Exception as e:                               # noqa: BLE001
            st[ix] = f"{type(e).__name__}: {str(e)[:120]}"
            continue
        if len(got) < WIKI_MIN[ix]:
            st[ix] = f"只有 {len(got)} 家，沿用舊的"
            continue
        cur = {k: v for k, v in cur.items() if v[0] != ix}
        for k, v in got.items():
            cur.setdefault(k, [ix] + v)
        st[ix] = len(got)
    if cur and cur != (old.get("s") or {}):
        if today is None:
            from ..clock import today_tw
            today = today_tw().isoformat()
        p = path or GICS
        p.write_text(json.dumps({"d": today, "s": dict(sorted(cur.items()))}, ensure_ascii=False, separators=(",", ":")) + "\n",
                     encoding="utf-8")
        st["saved"] = True
    return st


def codes_for(L: dict, held: list[str] | None = None) -> list[str]:
    """這一批：配置頁美股會出現的（fund_intro.qm_codes）＋名單前 LIST_N 名＋基金與 ETF 拿著的（uscard.held_codes；2026-12-24 起）。"""
    a, _ = FI.qm_codes(L)
    b = [str(x.get("c") or "") for x in ((L or {}).get("now") or {}).get("list") or []][:LIST_N]
    if held is None:
        try:
            from . import uscard as UC
            held = UC.held_codes(a)
        except Exception as e:                               # noqa: BLE001 —— 持股讀不到只少這一批
            print(f"[美股季報] 基金與 ETF 持有的名單讀不到：{type(e).__name__}: {e}")
            held = []
    return list(dict.fromkeys(c for c in a + b + held if c))


def build(L: dict, made: str | None = None, name_fetch=None, card_fetch=None) -> dict:
    """每週紀錄 L → 存檔內容（讀 ussxdata.data_dir() 的 sec/、screen、px/，USSX_DIR 指到資料分支）。
    card_fetch(代號們, {代號: CIK}) → secfin.card_facts 的結果（不給＝不補；同產業的公司先用選股那一份挑出來，再補這幾百家）。
    name_fetch＝ussxdata.names_for 的 fetch（本容器擋那斯達克：傳 lambda: {}）。"""
    from . import secfin as SF
    from . import ussxdata as UD
    memo: dict = {}
    pxm: dict = {}
    raw_, xs = {}, {}

    def px_of(k):
        if k not in pxm:
            try:
                pxm[k] = UD.load_px(k)
            except Exception:                                # noqa: BLE001
                pxm[k] = None
        return pxm[k]

    def sec_of(k):
        if k not in memo:
            try:
                p = px_of(k) or {}
                raw_[k] = SF.load(k) or {}
                memo[k] = summary(raw_[k], p.get("spl"), (p.get("d") or [None])[-1], xs.get(k))
            except Exception:                                # noqa: BLE001 —— 一家讀不到只少那一家
                memo[k] = None
        return memo[k]

    try:
        scr = UD.load_screen() or {}
    except Exception:                                        # noqa: BLE001
        scr = {}
    G = load_gics()
    gics = dict(G.get("s") or {})
    codes = codes_for(L)
    for c in codes:                                            # 不在成分股表裡的：這裡歸的產業，彼此也算同業（SNOW、NET、SHOP）
        if c in GICS_X and c not in gics:
            gics[c] = ["x", *GICS_X[c], ""]
    subs = {gics[c][2] for c in codes if c in gics}
    subs |= {y for x in list(subs) for y in GICS_NEAR.get(x, ())}
    keys = [k for k, v in gics.items() if v[2] in subs] + [c for c in codes if c not in gics]
    day = scr_day(scr, (UD.load_meta() or {}).get("screen"), codes, sec_of, px_of)
    scr, day = fresh_caps(scr, day, keys, px_of)
    raw, scr = scr, share_caps(scr, day, keys, sec_of, px_of)
    old, lost = (load() or {}).get("s") or {}, []
    if card_fetch or old:
        want = set(codes) | {r[0] for c in codes if gics for r in (peers(c, gics, scr, sec_of, px_of) or {}).get("rows") or []}
        if card_fetch:
            xs.update(card_fetch(sorted(want), {k: int(raw_[k]["cik"]) for k in want if (raw_.get(k) or {}).get("cik")}) or {})
        for k in xs:
            memo.pop(k, None)
        lost = [k for k in sorted(want) if k not in xs and (raw_.get(k) or {}).get("cik")]
        if lost:
            print(f"[美股季報] 稅前淨利、股東權益的補充 {len(xs)}／{len(want)} 家，{len(lost)} 家沒抓到（沿用上一份）：{'、'.join(lost[:12])}")
        _carry(sec_of, lost, old, lambda k: (px_of(k) or {}).get("spl"))
    orow = {r[0]: r for s in old.values() for r in (s.get("peer") or {}).get("rows") or []}
    out = {}
    for c in codes:
        x = sec_of(c) or ({"q": [], "sh": []} if c in GICS_X else None)      # 不在美國申報季報的（SPOT、ESLT）：只有同產業那張表，季報由財報分頁補（uscardpage.align）
        if x:
            x = dict(x)
            if c in ADS:
                x["ads"] = ADS[c]
                x["q"] = [[None if j in (6, 10) and v is None else round(v * ADS[c], 4) if j in (6, 10) else v for j, v in enumerate(r)] for r in x["q"]]
                x["sh"] = [[e, fd, round(v / ADS[c], 3)] for e, fd, v in x["sh"]]
            pr = peers(c, gics, scr, sec_of, px_of) if gics else None
            if pr:
                pr["rows"] = [[v if v is not None or j not in (3, 4, 5, 7) or r[0] not in lost or len(orow.get(r[0]) or []) <= j else orow[r[0]][j]
                               for j, v in enumerate(r)] for r in pr["rows"]]      # 這一輪沒抓到補充的同業：營益率、ROE、本益比、稅前淨利率沿用上一份的
                x["peer"] = pr
            mc = (scr.get(c) or [None] * 6)[5] if len(scr.get(c) or []) > 5 else None
            if mc and day and mc == raw[c][5]:                 # 沒有換成「股數 × 收盤」的那幾家
                x["cap"] = [round(mc / 1e8, 1), day]
            if x["q"] or x.get("peer"):
                out[c] = x
    if made is None:
        from ..clock import today_tw
        made = today_tw().isoformat()
    pc = sorted({r[0] for x in out.values() for r in (x.get("peer") or {}).get("rows") or []})
    names = {k: gics[k][3] for k in pc if (gics.get(k) or [None] * 4)[3]}
    miss = [k for k in pc if k not in names]
    if miss:
        names.update(UD.names_for(miss, old=(load() or {}).get("names") or {}, fetch=name_fetch))
    return {"ver": VER, "made": made, "sec": (SF.load_meta() or {}).get("asof"), "scr": day,
            "gics": G.get("d"), "codes": codes, "names": names, "s": out}


def _carry(sec_of, lost: list[str], old: dict, spl_of=lambda k: None) -> None:
    """這一輪沒抓到補充項目的公司（沒有設 SEC_CONTACT_EMAIL、逾時、那一家失敗）：同一季的淨利、EPS、股東權益、稅前淨利、特別股沿用上一份存檔的。
    只補空的；EPS 例外——營收、淨利都和上一份一樣的那一季，第四季 EPS 上一份是用平均股數修過的，用上一份的（中間有分割就不用）。"""
    for k in lost:
        F, O = sec_of(k), old.get(k) or {}
        n = ADS.get(k) or 1                                    # 存檔的 EPS 已經換算成一股存託憑證：換回一股普通股（build 後面會再換一次）
        o = {r[0]: [round(v / n, 4) if j in (6, 10) and v is not None and n != 1 else v for j, v in enumerate(r)] for r in O.get("q") or []}
        nosp = split_after(spl_of(k), O.get("sd") or "", (F or {}).get("sd") or "9999") == 1 if O.get("sd") else False
        for r in (F or {}).get("q") or []:
            p = o.get(r[0]) or []
            if not p:
                continue
            same = r[2] == p[2] and (r[5] is None or r[5] == p[5])
            for j in (5, 7, 9, PT, PREF):
                if r[j] is None and j < len(p):
                    r[j] = p[j]
            if nosp and p[6] is not None and (r[6] is None or same):
                r[6] = p[6]
            if nosp and r[10] is None and len(p) > 10:
                r[10] = p[10]


def strength(codes: list[str]) -> dict:
    """這幾檔最近一週的強度（1～99＝勝過幾 % 的美股；選股名單同一個算法：近 63、126、189、252 日漲幅加權，和選股範圍裡的股票一起排）→
    {"d": 那週最後一個交易日, "s": {代號: 強度}}。不在選股範圍裡（成交太少）但股價滿一年的，照它的漲幅排在哪裡就寫幾；不滿一年的沒有。要 numpy。"""
    from datetime import timedelta

    import numpy as np

    from . import ussxfeat as F
    from . import ussxpanel as UP
    from ..clock import today_tw
    P = UP.load(start=max(X.PX_START, (today_tw() - timedelta(days=1100)).isoformat()))
    wk = np.asarray(F.week_ends(P["cal"])[-1:])
    pb = F.price_block(P, wk)
    el = UP.eligible(P, liq=X.LIQ_MIN, rep=UP.report_days(P["cal"], P["sym"], UP.earnings()), D20=UP.dv20(P))
    use = pb["valid"] & el[wk]
    rs, sc = F.rs_rank(pb["score"], use)[0], pb["score"][0]
    base = np.sort(sc[use[0]])
    ix = {s: j for j, s in enumerate(P["sym"])}
    out = {}
    for c in codes:
        j = ix.get(c)
        if j is None or not pb["valid"][0][j]:
            continue
        v = rs[j] if np.isfinite(rs[j]) else np.clip(round(100 * np.searchsorted(base, sc[j]) / (len(base) + 1)), 1, 99)
        out[c] = int(v)
    return {"d": P["cal"][int(wk[0])], "s": out}


def load(path: Path | None = None) -> dict:
    """存檔；版本不同＝沒有。"""
    try:
        doc = json.loads((path or FIN).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return doc if doc.get("ver") == VER else {}


def save(doc: dict, path: Path | None = None) -> bool:
    """內容沒變（made 不算）就不寫；這次一家季報都沒有而舊檔有 → 也不寫（資料分支沒拉到；體檢第 6 條）。回有沒有寫。"""
    p = path or FIN
    old = load(p)
    if old.get("s") and not doc.get("s"):
        print("[美股季報] ⚠ 這次一家季報都沒有（資料分支沒拉到？），保留舊檔")
        return False
    if old and {k: v for k, v in old.items() if k != "made"} == {k: v for k, v in doc.items() if k != "made"}:
        return False
    fileio.write_text(p, json.dumps(doc, ensure_ascii=False, separators=(",", ":")) + "\n")
    return True
