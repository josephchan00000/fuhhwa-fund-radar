"""一份錢當兩份用（宇宙策略；規格 arm/lab/cosmospec.py，規劃 docs/lab_cosmos_plan.md）。

五個市場（台股、S&P 500、那斯達克 100、美國 10 年期公債、黃金）照波動大小分配，一半是底倉、一半看趨勢，漲勢中的短線急跌再加碼（拉回引擎）。
研究：TZ=Asia/Taipei python3 scripts/run_cosmos.py → data/lab/cosmos_research.json（資料或規格改了才重跑；頁面還沒有用到）。
tests/test_cosmos.py：和逐日直接算的版本比對、截掉後面的資料部位不變（沒有用到未來的資料）。

部位的意思：w[u, a]＝聯集日曆第 u 天收盤之後，市場 a 拿本金的幾倍；第 u 天賺的＝w[u−1] × 第 u 天的超額報酬。
"""
from __future__ import annotations

import bisect
import json
from datetime import date
from pathlib import Path

import numpy as np

from . import cosmospec as S
from . import tilt as TL
from . import xstrat as XT
from . import xstratspec as XS


PXD = Path(__file__).resolve().parents[2] / "data" / "lab" / "cosmos"


# ── 每個市場自己的日曆與超額報酬 ───────────────────────────────────────────────

def bond_px(y: float, cpn: float, yrs: float, m: int = S.BOND_COUPONS) -> float:
    """面額 1、票面利率 cpn、剩 yrs 年、半年付息的公債，殖利率 y 時的價格（不含已經累積的票息）。"""
    n = yrs * m
    d = (1 + y / m) ** -n
    return d + (cpn / m) * (1 - d) / (y / m) if y > 0 else 1 + cpn * yrs


def bond_ret(cal: list[str], y: np.ndarray) -> np.ndarray:
    """10 年期公債每天的含息報酬：前一天用面額買進，今天用新的殖利率重算價格，加上這幾天的票息。"""
    g = TL.day_gaps(cal)
    out = np.zeros(len(cal))
    for k in range(1, len(cal)):
        yrs = g[k] / S.DAY_COUNT
        out[k] = bond_px(y[k], y[k - 1], S.BOND_YEARS - yrs) - 1 + y[k - 1] * yrs
    return out


def price_only(name: str, rate: dict | None = None) -> dict:
    """只有價格的市場（data/lab/cosmos/{name}.json）：超額報酬＝價格漲跌，rate 有給就再扣聯邦基金利率（黃金）。"""
    q = json.loads((PXD / f"{name}.json").read_text(encoding="utf-8"))
    cal = sorted(d for d, v in q.items() if v and v > 0)
    px = np.array([float(q[d]) for d in cal])
    r = np.concatenate([[0.0], px[1:] / px[:-1] - 1])
    c = np.nan_to_num(TL.asof_daily(cal, rate)) / 100 * TL.day_gaps(cal) / S.DAY_COUNT if rate else 0.0
    return {"cal": cal, "px": px, "tot": r, "ex": r - c, "X": {"mk": name, "cal": cal, "px": px}}


def asset(a: str, D: dict | None = None) -> dict:
    """{"cal", "px": 價格（拉回引擎用）, "tot": 每天含息報酬, "ex": 每天超額報酬}。"""
    D = D if D is not None else TL.load_carry()
    if a == "gold":
        return price_only("gold", D["effr"])
    if a == "bond":
        from . import heatdata as HD
        q = HD.load("us_h15") or {}
        cal = sorted(d for d, v in q.items() if v and v[-1] is not None)
        y = np.array([float(q[d][-1]) for d in cal]) / 100
        tot = bond_ret(cal, y)
        rate = np.nan_to_num(TL.asof_daily(cal, D["effr"])) / 100
        return {"cal": cal, "px": None, "tot": tot, "ex": tot - rate * TL.day_gaps(cal) / S.DAY_COUNT}
    X = XT.data(a)
    c = TL.carry_inputs(a, X["cal"], X["px"], D)
    return {"cal": X["cal"], "px": X["px"], "tot": c["tot"], "ex": c["tot"] - c["rate"] * c["days"] / S.DAY_COUNT, "X": X}


def ewvol(r: np.ndarray, com: int = S.VOL_COM) -> np.ndarray:
    """每天收盤後的年波動（含當天）：指數加權的平方平均減平均的平方。"""
    al = 1 / (1 + com)
    n = m1 = m2 = 0.0
    out = np.full(len(r), np.nan)
    for k in range(1, len(r)):
        n = n * (1 - al) + 1
        m1 = m1 * (1 - al) + r[k]
        m2 = m2 * (1 - al) + r[k] * r[k]
        out[k] = max(m2 / n - (m1 / n) ** 2, 0) ** 0.5 * S.ANN ** 0.5
    return out


def score(ex: np.ndarray, looks) -> np.ndarray:
    """趨勢分數（0～1）：幾段回看裡累積超額報酬 ＞ 0 的比例；"ma200"＝累積超額淨值在 200 日均線上。最長那段還沒滿＝nan。"""
    lv = np.cumsum(np.log1p(ex))
    T = len(ex)
    if looks == "ma200":
        e = np.exp(lv)
        return np.where(np.isfinite(XT.sma(e, 200)), (e > XT.sma(e, 200)).astype(float), np.nan)
    out = np.zeros(T)
    for L in looks:
        up = np.full(T, np.nan)
        up[L:] = (lv[L:] - lv[:-L] > 0).astype(float)
        out = out + up
    return out / len(looks)


# ── 部位 ────────────────────────────────────────────────────────────────────

def week_ends(cal: list[str], nxt: str | None = None) -> list[int]:
    """每個 ISO 週的最後一個交易日（最後一週還沒過完＝最後一天不是星期五以後就不算；nxt＝下一個交易日，知道就照它判斷：星期五休市的那一週）。"""
    wk = [date.fromisoformat(d).isocalendar()[:2] for d in cal]
    out = [k for k in range(len(cal) - 1) if wk[k] != wk[k + 1]]
    if cal and (date.fromisoformat(cal[-1]).weekday() >= 4 or (nxt and date.fromisoformat(nxt).isocalendar()[:2] != wk[-1])):
        out.append(len(cal) - 1)
    return out


def trend_w(A: dict, U: list[str], looks=S.LOOKS, vol_t: float = S.VOL_T, cap: float = S.CAP_TREND,
            one: float = S.CAP_ONE, base: float = S.BASE, nxt: str | None = None, goal: list | None = None) -> np.ndarray:
    """趨勢引擎的部位 w[u, a]（A＝{代號: asset()}，U＝聯集日曆）。base＝底倉比例，1＝不看趨勢（B4）、0＝全看趨勢。
    nxt＝最後一天之後的下一個交易日（紙上成績用）；goal＝給一個空清單，放進最後一次決定的部位（可能還沒換）。"""
    ks = list(A)
    sc = [base + (1 - base) * score(A[a]["ex"], looks) for a in ks]
    vo = [ewvol(A[a]["ex"]) for a in ks]
    cals = [A[a]["cal"] for a in ks]
    w = np.zeros((len(U), len(ks)))
    cur = np.zeros(len(ks))                               # 決定好的目標（買賣要到各市場下一個交易日收盤）
    todo: dict[int, list] = {}
    dec = {}
    for u in week_ends(U, nxt):
        t = np.zeros(len(ks))
        for j in range(len(ks)):
            k = bisect.bisect_right(cals[j], U[u]) - 1
            if k >= 0 and np.isfinite(sc[j][k]) and vo[j][k] > 0:
                t[j] = sc[j][k] * min(one, vol_t / vo[j][k])
        if t.sum() > cap:
            t *= cap / t.sum()
        new = np.where((t > 0) & (np.abs(t - cur) < S.BUFFER), cur, t)
        if new.sum() > cap + 1e-12:                       # 不動的加起來會超過上限就照目標調
            new = t
        dec[u] = new
        cur = new
    if goal is not None:
        goal[:] = cur.tolist()
    uix = {d: i for i, d in enumerate(U)}
    for u, new in dec.items():
        for j in range(len(ks)):
            k = bisect.bisect_right(cals[j], U[u]) + S.LAG - 1
            if k < len(cals[j]):
                todo.setdefault(uix[cals[j][k]], []).append((j, new[j]))
    now = np.zeros(len(ks))
    for u in range(len(U)):
        for j, v in todo.get(u, ()):                      # 同一天有兩個決定（假期後）＝後面那個算數（照決定的先後放進來）
            now[j] = v
        w[u] = now
    return w


def pull_trades(X: dict, lag: int = 1) -> tuple[list, dict]:
    """沒有登記在總經策略裡的市場：RSI(2) 同一套規則（200 日線上、2 日 RSI ＜ 10 買、站上 5 日線賣），隔天收盤進出。"""
    p = next(s for s in XS.STRATS if s["k"] == S.PULL)["p"]
    px = X["px"]
    with np.errstate(invalid="ignore"):
        setup = (px > XT.sma(px, p["ma"])) & (XT.rsi(px, p["rsi_n"]) < p["rsi_max"])
        out = px > XT.sma(px, p["exit_ma"])
    return XT.sig_trades(setup, out, p["ma"], lag)


def pull_state(a: str, X: dict) -> np.ndarray:
    """拉回引擎：那個市場自己的日曆，第 k 天收盤後有沒有拿（總經策略 RSI(2) 同一套）。"""
    if a in XS.MARKETS:
        return XT.held_pos(XT.Ctx(X), next(s for s in XS.STRATS if s["k"] == S.PULL))
    tr, st = pull_trades(X)
    out = np.zeros(len(X["px"]))
    for _, e, _, q in tr:
        out[e:q] = 1.0
    if st.get("st") in ("hold", "sell") and st.get("e") is not None and st["e"] < len(out):
        out[st["e"]:] = 1.0
    return out


def pull_w(A: dict, U: list[str], on=S.PULL_ON, cap: float = S.CAP_PULL) -> np.ndarray:
    """拉回引擎的部位：正在拿的市場平分 cap。台股收盤早於美股，所以台股那天只看得到美股前一天為止的狀態。"""
    ks = list(A)
    st = {a: pull_state(a, A[a]["X"]) for a in ks if a in on}
    w = np.zeros((len(U), len(ks)))
    own = {a: {d: i for i, d in enumerate(A[a]["cal"])} for a in st}
    cur = {a: 0.0 for a in st}
    last = {a: 0.0 for a in st}                           # 聯集日曆上到前一天為止的狀態
    for u, d in enumerate(U):
        new = {a: (st[a][own[a][d]] if d in own[a] else last[a]) for a in st}
        for a in st:
            if d not in own[a]:
                continue
            see = {b: (last[b] if a == "tw" and b != "tw" else new[b]) for b in st}
            see[a] = new[a]
            n = sum(1 for v in see.values() if v)
            cur[a] = cap / n if new[a] else 0.0
        last = new
        for j, a in enumerate(ks):
            if a in st:
                w[u, j] = cur[a]
    return w


# ── 淨值 ────────────────────────────────────────────────────────────────────

def on_union(A: dict, U: list[str], f: str) -> np.ndarray:
    ix = {d: i for i, d in enumerate(U)}
    out = np.zeros((len(U), len(A)))
    for j, a in enumerate(A):
        for d, v in zip(A[a]["cal"], A[a][f]):
            i = ix.get(d)
            if i is not None:
                out[i, j] = v
    return out


def cash_ret(U: list[str], D: dict, k: str = S.CASH_RATE) -> np.ndarray:
    r = TL.asof_monthly(U, D["cbc"]) if k == "tw" else TL.asof_daily(U, D["effr"])
    return np.nan_to_num(r) / 100 * TL.day_gaps(U) / S.DAY_COUNT


def run(w: np.ndarray, E: np.ndarray, cash: np.ndarray, roll: np.ndarray, lo: int,
        cost: float = S.COST, fee: float = 0.0) -> dict:
    """部位 → 每天的報酬（lo 那天收盤照當時的部位開始，不收進場成本；同 practspec）。{"ex": 扣成本的超額, "r": 加上利息}"""
    ex = np.zeros(len(w))
    ex[1:] = (w[:-1] * E[1:]).sum(1)
    trade = np.zeros(len(w))
    trade[1:] = np.abs(w[1:] - w[:-1]).sum(1) * cost
    hold = np.zeros(len(w))
    hold[1:] = (w[:-1] * (roll * 2 * cost + fee)).sum(1) / S.ANN
    ex = ex - trade - hold
    ex[:lo + 1] = 0
    r = ex + S.CASH_ON * cash
    r[:lo + 1] = 0
    return {"ex": ex, "r": r, "turn": np.abs(np.diff(w[lo:], axis=0)).sum()}


def stats(r: np.ndarray, ex: np.ndarray, U: list[str], a: int, b: int) -> dict:
    """第 a 天收盤到第 b 天收盤：100 萬變多少、年化、波動、每一分風險賺的（超額）、最慘跌、最差一年、單日最慘。"""
    q, x = r[a + 1:b + 1], ex[a + 1:b + 1]
    eq = np.concatenate([[1.0], np.cumprod(1 + q)])
    yrs = (date.fromisoformat(U[b]) - date.fromisoformat(U[a])).days / 365.25
    pk = np.maximum.accumulate(eq)
    i = int(np.argmax(1 - eq / pk))
    per = len(q) / yrs
    ys: dict[str, float] = {}
    for d, v in zip(U[a + 1:b + 1], q):
        ys[d[:4]] = ys.get(d[:4], 1.0) * (1 + v)
    full = {y: v - 1 for y, v in ys.items() if (y > U[a][:4] or U[a][5:] <= "01-05") and (y < U[b][:4])}
    return {"x": float(eq[-1]), "cagr": float(eq[-1] ** (1 / yrs) - 1), "vol": float(q.std() * per ** 0.5),
            "sr": float(x.mean() / x.std() * per ** 0.5) if x.std() > 0 else None, "mdd": float(1 - eq[i] / pk[i]),
            "mdd_d": [U[a + int(np.argmax(eq[:i + 1]))], U[a + i]], "day": float(q.min()), "worst": min(full.values()) if full else None,
            "yrs": round(yrs, 2), "years": {y: round(v, 4) for y, v in {**full, U[b][:4]: ys[U[b][:4]] - 1}.items()}}


def union(A: dict) -> list[str]:
    return sorted({d for a in A.values() for d in a["cal"]})


def fixed(w: np.ndarray, lo: int) -> np.ndarray:
    """B3：每天都拿整段期間的平均部位。"""
    return np.ones((len(w), 1)) * w[lo:-1].mean(0)
