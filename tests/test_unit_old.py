"""2026-06 以前的股數變動（scripts/run_unit_old.py → data/lab/unit_old.json）與 Yahoo 弄錯的股數單位（arm/lab/yunit.py）。"""
import bisect
import math
import statistics

from datetime import date, timedelta

from arm.lab import store
from arm.lab import yunit as F
from scripts import run_unit_old as U


def test_stock_dividend_or_rights_issue():
    """證交所的表上兩種都寫「權」：用股數反推認購價。"""
    k = 1 / 1.1                                                                         # 配股 10%：股數剛好多一成
    assert not U.is_cash({"2025-08": (50, 1000), "2025-09": (50, 1100)}, {}, "2025-09-10", k)
    ms = {"2023-10": (150, 1000), "2023-11": (140, 1000), "2023-12": (140, 1200)}        # 增資 20%、參考價只少 2%：認購價約市價 88%
    assert U.is_cash(ms, {}, "2023-11-08", 0.98)
    assert U.is_cash({"2025-08": (50, 1000), "2025-09": (50, 1000), "2025-10": (50, 1000)}, {}, "2025-09-10", 0.95)   # 股數一直沒變：不是配股
    mid = {"2024-06": (28, 1000), "2024-07": (42, 1500)}                                 # 認購價約市價一半：看 Yahoo 有沒有跳
    x = (1 + 0.5 * 0.4) / 1.5
    assert U.is_cash(mid, {}, "2024-07-02", x, flat=True) and not U.is_cash(mid, {}, "2024-07-02", x, flat=False)


def test_share_ratio_that_is_a_round_dividend_is_used_as_is():
    assert U.plain(math.log(1 / 1.2)) and U.plain(math.log(1 / 1.025)) and not U.plain(math.log(0.901526))              # 鴻海 2013：還有員工分紅配股


def test_list_is_sane():
    d = store.read_json("unit_old.json")
    rows, cash = {(r[1], r[0]) for r in d["rows"]}, {(c, x) for x, c in d["cash"]}
    assert len(rows) == len(d["rows"]) > 1000 and len(cash) == len(d["cash"]) > 400 and not rows & cash
    assert all(r[0] < d["until"] and 0 < r[2] < 60 and (r[2] > 1) == (r[3] == "cut") for r in d["rows"])


def _days(n, start="2024-01-02"):
    d, out = date.fromisoformat(start), []
    while len(out) < n:
        if d.weekday() < 5:
            out.append(d.isoformat())
        d += timedelta(1)
    return out


def _make(ex=120, k=1 / 1.1, n=240, p0=100.0, refund=0.0):
    """當時成交價（都在升降單位上）與換算對的價格；第 ex 天除權，倍數 k。"""
    t, then, p = _days(n), [], p0
    for i in range(n):
        p = (p - refund) * k if i == ex else p
        p *= 1 + 0.012 * math.sin(i * 1.7) + 0.0006
        q = [round(p * m * 2) / 2 for m in (1.0, 1.01, 0.99, 1.002)]                    # 100～500 元：升降單位 0.5
        then.append((q[0], max(q), min(q), q[3]))
    good = [tuple((x - refund) * k for x in q) if i < ex else q for i, q in enumerate(then)]
    off = {t[i]: then[i][3] for i in range(n) if i + 1 == n or t[i][:7] != t[i + 1][:7]}   # 月底官方收盤
    off[t[ex - 1]] = then[ex - 1][3]
    return t, then, good, off


def _check(px, res, good, tol=0.0006):
    f, only = res
    for i, (q, g) in enumerate(zip(px, good)):
        for m in range(4):
            assert abs(q[m] * f[i] * (only.get(i, 1.0) if m == 3 else 1.0) / g[m] - 1) < tol, (i, m, f[i], only.get(i))


def test_each_way_yahoo_gets_the_share_unit_wrong():
    k, ex = 1 / 1.1, 120
    t, then, good, off = _make(ex, k, p0=200.0)
    ev, eve = [(t[ex], k, "stk")], [t[ex - 1]]
    _check(good, F.solve(t, good, ev, [], off, eve), good)                               # 本來就對：一天都不動
    assert set(F.solve(t, good, ev, [], off, eve)[0]) == {1.0}
    _check(then, F.solve(t, then, ev, [], off, eve), good)                               # 整件沒換
    twice = [tuple(x * k for x in q) if i < ex else q for i, q in enumerate(good)]
    _check(twice, F.solve(t, twice, ev, [], off, eve), good)                             # 換了兩次
    few = [q if i < ex - 1 else good[i] for i, q in enumerate(then)]
    _check(few, F.solve(t, few, ev, [], off, eve), good)                                 # 只換除權前一天
    late = [tuple(x * k for x in q) if ex <= i < ex + 15 else q for i, q in enumerate(good)]
    _check(late, F.solve(t, late, ev, [], off, eve), good)                               # 晚 15 天才換（升降單位對不上）
    close = [q[:3] + (q[3] * 0.96,) if i == ex - 1 else q for i, q in enumerate(good)]
    r = F.solve(t, close, ev, [], off, eve)
    assert set(r[0]) == {1.0} and list(r[1]) == [ex - 1]                                 # 除權前一天只有收盤先扣：只改收盤
    _check(close, r, good)


def test_split_not_converted_and_noise_is_left_alone():
    t, then, good, off = _make(120, 0.5, p0=400.0)
    ev = [(t[120], 0.5, "par")]
    _check(then, F.solve(t, then, ev, [], off, [t[119]]), good)
    bad = dict(off)
    d = sorted(off)[2]
    bad[d] *= 1.03                                                                       # 一個月底收盤怪怪的、大小也不像任何事件 → 不改
    assert set(F.solve(t, good, ev, [], bad, [t[119]])[0]) == {1.0}


def test_capital_reduction_with_cash_back_counts_the_cash():
    """長榮 2022：100 元的股票減資六成、每股退 6 元，復牌參考價＝(前收 − 6) × 2.5。Yahoo 只乘 2.5 的話，看起來那天假跌 6%。"""
    k, ex = 2.5, 120
    t, then, good, off = _make(ex, k, p0=110.0, refund=6.0)
    px = [tuple(x * k for x in q) if i < ex else q for i, q in enumerate(then)]
    ev = [(t[ex], k, "cut")]
    f, _ = F.solve(t, px, ev, [], off, [])
    back = (then[ex - 1][3] - 6.0) / then[ex - 1][3]
    assert abs(f[0] / back - 1) < 0.001 and f[ex] == 1.0 and abs(px[ex - 1][3] * f[ex - 1] / good[ex - 1][3] - 1) < 0.001
    f, _ = F.solve(t, px, ev, [], off, [], {t[ex]: (then[ex - 1][3], then[ex - 1][3] * k)})      # 交易所參考價說沒有退錢（彌補虧損）→ 不動
    assert set(f) == {1.0}


def test_yahoo_files_agree_with_exchange_reference_prices():
    """減資、改面額的參考價（交易所，2026-06 起）：Yahoo 那份的前一天收盤就要等於它。"""
    n = 0
    for d, c, p, ref, _ in store.read_json("unitchg.json")["rows"]:
        doc = store.read("v3px", c)
        if doc and p and doc.get("src") == "yahoo" and doc["t"][0] < d <= doc["t"][-1]:
            i = bisect.bisect_left(doc["t"], d)
            n += 1
            assert abs(doc["c"][i - 1] / ref - 1) < 0.006, (d, c)
    assert n >= 8
    doc = store.read("v3px", "3563")                                                     # 牧德 2025-11-04 配股一成：前後不再假跌一成
    i = bisect.bisect_left(doc["t"], "2025-11-04")
    r = [doc["c"][j] / doc["c"][j - 1] for j in range(i - 12, i + 3)]
    assert min(r) > 0.89 and max(r) < 1.11


def test_days_with_official_prices_follow_the_official_prices():
    """2026-06 起每天都有官方開高低收：Yahoo 在除權息、現金增資前 5～8 天整段多扣一次的（3149 2026-07 多扣 6.5%），照官方改；一直差到現在的（減資退股款）不動。"""
    t = [f"2026-07-{d:02d}" for d in range(1, 29)]
    real = [(100.0 + i, 102.0 + i, 99.0 + i, 101.0 + i) for i in range(28)]
    day = {d: list(p) for d, p in zip(t, real)}
    bad = [tuple(round(x / 1.065, 4) for x in p) if 8 <= i < 15 else p for i, p in enumerate(real)]
    m = F.by_day(t, bad, [], day)
    assert [i for i, x in enumerate(m) if x != 1.0] == list(range(8, 15)) and all(abs(m[i] - 1.065) < 1e-4 for i in range(8, 15))
    assert set(F.by_day(t, [tuple(x / 1.03 for x in p) if i < 15 else p for i, p in enumerate(real)], [], day)) == {1.0}          # 開頭一路差到事件那天：不是這種錯
    only = [(p[0], p[1], p[2], p[3] / 1.004) if i == 10 else p for i, p in enumerate(real)]
    assert set(F.by_day(t, only, [], day)) == {1.0}                                                                       # 只有收盤錯：留給 solve
    assert set(F.by_day(t, bad, [], {})) == {1.0}


def test_files_match_the_daily_official_prices_after_2026_06():
    """檔案和每天的官方收盤對得上；對不上的只剩減資退股款與配股同日現金增資那幾家。"""
    from arm.lab import epsunit, store
    ev, off = epsunit.events(), {}
    for d, doc in store.load("mkt"):
        for k in ("q_tw", "q_tp"):
            for c, q in (doc.get(k) or {}).items():
                if len(c) == 4 and q and q[3]:
                    off.setdefault(c, {})[d] = q[3]
    bad = set()
    for c, o in off.items():
        x = store.read("v3px", c)
        if not x or x.get("src") != "yahoo":
            continue
        r = {d: math.log(o[d] * math.prod(k for e, k, _ in ev.get(c) or [] if d < e <= x["t"][-1]) / p) for d, p in zip(x["t"], x["c"]) if d in o and p}
        if len(r) >= 20 and max(abs(v - statistics.median(list(r.values())[-15:])) for v in r.values()) > 0.004:
            bad.add(c)
    assert len(bad) <= 14, sorted(bad)
