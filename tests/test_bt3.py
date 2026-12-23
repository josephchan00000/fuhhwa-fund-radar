"""回測方法 v3（arm/lab/bt3.py）：成本、資金帳戶、因子檢定、統計、報酬型態、評級。"""
import math

import pytest

from arm.lab import bt3


class _P:
    """最小的 Px 介面：cal、T、s、cap、liq、codes、close_on_or_before。"""

    def __init__(self, ser: dict, T: int, cap: float = 400e8, liq: float = 5e8):
        self.T, self.cal = T, [f"2026-01-{i + 1:02d}" for i in range(T)]
        self.s = {c: {"o": [float(x) for x in o], "c": [float(x) for x in cl], "h": [x * 1.01 for x in cl],
                      "l": [x * 0.99 for x in cl], "v": [1.0] * T} for c, (o, cl) in ser.items()}
        self.cap = {c: [cap] * T for c in ser}
        self.liq = {c: [liq] * T for c in ser}
        self.codes = sorted(ser)

    def close_on_or_before(self, c, x, lo):
        for i in range(x, lo - 1, -1):
            if self.s[c]["c"][i]:
                return self.s[c]["c"][i]
        return None


def test_costs_match_plan():
    assert abs(bt3.rt_cost("L") - 0.004798) < 1e-9                         # 0.04%×2＋稅 0.3%＋滑價 0.05%×2
    assert abs(bt3.rt_cost("M") - 0.006798) < 1e-9
    assert abs(bt3.rt_cost("L", 2) - 2 * bt3.rt_cost("L")) < 1e-12
    assert bt3.bucket_of(500e8) == "L" and bt3.bucket_of(100e8) == "M" and bt3.bucket_of(10e8) is None


def test_newey_west_t_and_spearman():
    assert abs(bt3.nw_t([1, 2, 3, 4], lag=0) - 2.5 / math.sqrt(1.25 / 4)) < 1e-9
    assert abs(bt3.nw_t([1, 2, 3, 4], lag=1) - 4.0) < 1e-9                  # 正自我相關 → t 變小
    assert bt3.nw_t([1.0, 1.0]) is None
    assert bt3.spearman([1, 2, 3, 4], [10, 20, 30, 40]) == pytest.approx(1.0)
    assert bt3.spearman([1, 2, 3, 4], [4, 3, 2, 1]) == pytest.approx(-1.0)
    assert bt3.spearman([1, 1, 1], [1, 2, 3]) is None


def test_payoff_rules_standard_and_big_upside():
    u = lambda rs: [{"r": r, "hd": 21} for r in rs]
    p = bt3.payoff(u([5, -2, 3, -1, 4]))                                    # 賺錢機率 60%、每月 +1.8%
    assert p["ok"] and p["path"] == "一般" and p["win"] == 60 and abs(p["ratio"] - 4 / 1.5) < 1e-9
    p = bt3.payoff(u([10, -1, -1, 12, -1]))                                 # 40%、賺賠比 11、每月 +3.8%
    assert p["ok"] and p["path"] == "上漲空間大"
    assert not bt3.payoff(u([0.5, 0.4, -0.1]))["ok"]                        # 機率高但太薄
    p = bt3.payoff([{"r": 2.0, "hd": 5}, {"r": 1.0, "hd": 5}])               # 每月平均＝平均 ÷ 持有月數
    assert abs(p["m"] - 1.5 / (5 / 21)) < 1e-9 and p["ratio"] == math.inf


def test_sel_stats_drop_top_five_percent():
    us = [{"d": f"2026-{1 + i % 12:02d}-01", "xe": float(i)} for i in range(20)]
    s = bt3.sel_stats(us)
    assert s["n"] == 20 and s["k_drop"] == 1 and abs(s["drop5"] - sum(range(19)) / 19) < 1e-9
    assert s["pos"] == 95


def test_account_rollover_limit_up_and_liquidation():
    T = 7
    A = ([100, 100, 100, 110, 110, 110, 110], [100, 100, 110, 110, 121, 121, 121])
    B = ([50, 50, 50, 55, 50, 50, 50], [50, 50, 50, 50, 50, 50, 50])       # 第 3 天開盤 55 ≥ 50×1.095 → 漲停買不到
    P = _P({"A": A, "B": B}, T)
    acc = bt3.account(P, [(0, 2, ["A"]), (2, 4, ["A", "B"]), (5, 6, ["B"])], "L", mult=0)
    r = [u["r"] for u in acc["units"]]
    assert r == pytest.approx([10.0, 5.0, 0.0])                             # 第二期 A 減到一半、B 買不到 → 半倉 +10%
    assert [u["lim"] for u in acc["units"]] == [0, 1, 0]
    assert acc["curve"][-1][1] == pytest.approx(1.155)
    assert acc["units"][1]["to"] == pytest.approx(0.0)                      # 續抱 A 只減碼、沒有買進


def _rand_panel(seed: int, n: int = 6, T: int = 80):
    """亂數價格：偶爾沒有成交、漲停開盤、整天鎖跌停（測帳戶的各種分支）。"""
    import random
    rnd = random.Random(seed)
    s = {}
    for k in range(n):
        c, o, cl, h, lo = 100.0, [], [], [], []
        for _ in range(T):
            r = rnd.random()
            if r < 0.03:
                o.append(None), cl.append(None), h.append(None), lo.append(None)
                continue
            if r > 0.97:
                v = round(c * 0.9, 2)
                o.append(v), cl.append(v), h.append(v), lo.append(v)
                c = v
                continue
            op = c * 1.1 if r < 0.06 else c * (1 + rnd.uniform(-0.04, 0.04))
            nc = op * (1 + rnd.uniform(-0.05, 0.05))
            o.append(round(op, 2)), cl.append(round(nc, 2)), h.append(round(max(op, nc) * 1.01, 2)), lo.append(round(min(op, nc) * 0.99, 2))
            c = nc
        s[f"S{k}"] = {"o": o, "c": cl, "h": h, "l": lo}
    P = _P({}, T)
    P.s, P.codes = s, sorted(s)
    return P, sorted(s)


def test_account_matches_pre_fix_reference_without_overlap():
    """2026-10-23 修正重疊的算法：兩期不重疊（相連續抱、隔開、無效的期、漲停、鎖跌停、沒有成交、開高不追、停損）時，
    每期報酬、淨值曲線、逐筆紀錄都要和修正前的寫法（tests/_acct_ref.py）逐位相同。"""
    import random
    import sys
    from pathlib import Path
    sys.path.insert(0, str(Path(__file__).parent))
    from _acct_ref import account_ref
    from arm.lab import optim as O
    for seed in range(60):
        P, cs = _rand_panel(seed)
        rnd = random.Random(seed * 7 + 1)
        per, t = [], rnd.randint(0, 5)
        while t < P.T - 3:
            x = min(P.T - 1, t + rnd.randint(2, 12))
            per.append((t, x, rnd.sample(cs, rnd.randint(1, 4)) if rnd.random() > 0.05 else []))
            t = x + rnd.choice([0, 0, 0, 1, 3, 5])
        for mult in (0.0, 1.0, 2.0):
            for limit in (True, False):
                for g, st in ((None, None), (0.03, None), (None, 0.08)):
                    la, lb = [], []
                    a = account_ref(P, per, "M", mult=mult, limit=limit, gap=g, stop=st, log=la)
                    b = O.account_v(P, per, "M", mult=mult, limit=limit, gap=g, stop=st, log=lb)
                    assert a == b and la == lb, (seed, mult, limit, g, st)
                    if g is None and st is None:
                        c = bt3.account(P, per, "M", mult=mult, limit=limit)
                        assert c["curve"] == a["curve"]
                        assert c["units"] == [{k: v for k, v in u.items() if k not in ("gap", "stop")} for u in a["units"]]


def test_account_overlap_splits_capital_instead_of_counting_twice():
    """兩期重疊（財報驚喜年報那一期和第一季那一期）：新一期開盤時兩期各一半，先到期的賣掉、隔天開盤加進另一期。
    每期自己的報酬不變；整個帳戶不再用後一天的錢買前一天的股票（修正前多算 30%）。"""
    import sys
    from pathlib import Path
    sys.path.insert(0, str(Path(__file__).parent))
    from _acct_ref import account_ref
    T = 18
    A = ([10 + i for i in range(T)], [10.5 + i for i in range(T)])
    B = ([20 + 2 * i for i in range(T)], [21 + 2 * i for i in range(T)])
    P = _P({"A": A, "B": B}, T)
    per = [(0, 10, ["A"]), (5, 15, ["B"])]
    acc, ref = bt3.account(P, per, "L", mult=0), account_ref(P, per, "L", mult=0)
    assert [u["r"] for u in acc["units"]] == pytest.approx([u["r"] for u in ref["units"]])
    shA = 1.0 / A[0][1]
    shB = shA / 2 * A[0][6] / B[0][6] + shA / 2 * A[1][10] / B[0][11]       # 第 6 天開盤平分、第 10 天收盤 A 到期、第 11 天開盤加碼 B
    assert acc["curve"][-1] == (15, pytest.approx(shB * B[1][15]))
    assert ref["curve"][-1][1] > acc["curve"][-1][1] * 1.2                   # 修正前的寫法多算
    days = [i for i, _ in acc["curve"]]
    assert days == sorted(set(days)) and days[0] == 0 and days[-1] == 15     # 一天一點、不倒退
    for i, v in acc["curve"]:                                                # 每天的淨值＝兩份持股的市值（沒有成本）
        if 6 <= i <= 10:
            assert v == pytest.approx(shA / 2 * (A[1][i] + A[0][6] / B[0][6] * B[1][i]))


def test_account_overlap_log_keeps_each_list_paired():
    """重疊的兩期持有同一檔時，逐筆紀錄依「份」排（前一份全部在前），trades.trips 才配得對。"""
    from arm.lab import trades
    T = 18
    P = _P({"A": ([10] * T, [10] * T), "B": ([20 + i for i in range(T)], [20 + i for i in range(T)]),
            "C": ([30] * T, [30] * T)}, T)
    log: list = []
    bt3.account(P, [(0, 10, ["A", "B"]), (5, 15, ["B", "C"])], "L", mult=0, log=log)
    tp, _ = trades.trips(log)
    got = sorted((q["c"], q["k0"], q["j"], q["i"]) for q in tp)
    assert got == [("A", 0, 1, 10), ("B", 0, 1, 10), ("B", 1, 6, 15), ("C", 1, 6, 15)]


def test_account_round_trip_cost_and_vs_ew():
    T = 4
    P = _P({"A": ([100] * T, [100] * T), "B": ([100] * T, [100, 100, 102, 104])}, T)
    acc = bt3.account(P, [(0, 2, ["A"])], "L")
    assert acc["units"][0]["r"] == pytest.approx(-bt3.rt_cost("L") * 100, abs=1e-3)   # 價格不動 → 只剩來回成本
    ew = bt3.account(P, [(0, 2, ["A", "B"])], "L", mult=0, limit=False)
    U = bt3.vs_ew(acc, ew)
    assert U[0]["ew"] == pytest.approx(1.0) and U[0]["xe"] == pytest.approx(U[0]["r"] - 1.0)


def test_quint_monotone_signal():
    T, n = 3, 25
    ser = {f"S{i:02d}": ([100] * T, [100, 100, 100 + i]) for i in range(n)}  # 分數越高、下一期漲越多
    P = _P(ser, T)
    rows = [(0, 2, {c: float(i) for i, c in enumerate(sorted(ser))})]
    q = bt3.quint(P, rows)
    assert q["n"] == 1 and q["mono"] == pytest.approx(1.0) and q["ic"] == pytest.approx(1.0)
    assert q["sp"] == pytest.approx(20.0)                                   # 最高組平均 +22%、最低組 +2%
    q2 = bt3.quint(P, rows, asc=True)                                       # 反轉策略：選分數低的那端
    assert q2["sp"] == pytest.approx(-20.0) and q2["ic"] == pytest.approx(-1.0)


def test_trade_units_and_slots():
    T = 6
    P = _P({"A": ([100] * T, [100, 100, 105, 110, 110, 110]), "B": ([100] * T, [100] * T)}, T)
    I = [1.0, 1.0, 1.01, 1.02, 1.02, 1.02]
    IO = [1.0, 1.0, 1.0, 1.01, 1.02, 1.02]
    EW = {"L": (I, IO), "M": (I, IO)}
    trs = [{"c": "A", "d": P.cal[0], "st": "closed", "held": 3, "r": 10.0 - 0.585},
           {"c": "B", "d": P.cal[1], "st": "closed", "held": 3, "r": -0.585}]
    U = bt3.trade_units(trs, P, EW)
    assert U[0]["b"] == "L" and U[0]["x"] == 3 and U[0]["r"] == pytest.approx(10.0 - bt3.rt_cost("L") * 100)
    assert U[0]["xe"] == pytest.approx(U[0]["r"] - 2.0)                     # 等權開盤 1.0 → 收盤 1.02
    sl = bt3.slots(P, U, n=1)
    assert sl["taken"] == 1 and sl["skipped"] == 1                          # 一格：B 進場時 A 還在
    assert sl["curve"][-1][1] == pytest.approx(1 + U[0]["r"] / 100)


def test_grade3_rules():
    sel = {"n": 40, "xe": 1.2, "t": 2.4, "drop5": 0.8}
    pay = {"n": 40, "ok": True, "win": 65, "m": 1.5, "ratio": 1.8}
    nb = {"n": 9, "pos": 9}
    g = bt3.grade3(sel, pay, 1.0, nb)
    assert g["grade"] == "B" and "樣本外尚未驗證" in g["why"]
    g = bt3.grade3(sel, pay, 1.0, nb, oos={"n": 60, "xe": 0.5, "t": 1.3}, fwd={"n": 12, "xe": 0.4})
    assert g["grade"] == "A" and g["why"] == []
    assert bt3.grade3(sel, {**pay, "ok": False, "win": 50, "m": 0.4, "ratio": 1.0}, 1.0, nb)["grade"] == "C"
    assert bt3.grade3({**sel, "drop5": -0.1}, pay, -0.2, nb)["grade"] == "C"     # 穩健度兩項未過
    assert bt3.grade3(sel, pay, 1.0, {"n": 9, "pos": 4})["grade"] == "C"         # 鄰近不到一半為正
    g = bt3.grade3(sel, pay, 1.0, {"n": 9, "pos": 5})
    assert g["grade"] == "B" and any("參數鄰近" in w for w in g["why"])
    assert bt3.grade3(sel, pay, 1.0, nb, oos={"n": 60, "xe": -0.3, "t": -1.0})["grade"] == "C"


def test_v3data_columns_month_ends_and_caps(tmp_path, monkeypatch):
    from datetime import date
    from arm import clock
    from arm.lab import store, v3data
    monkeypatch.setattr(store, "LAB", tmp_path)
    monkeypatch.setattr(clock, "today_tw", lambda: date(2013, 3, 15))
    cal = ["2013-01-30", "2013-01-31", "2013-02-26", "2013-02-27", "2013-03-01"]
    assert v3data.month_ends(cal, k=2) == [("2013-01", ["2013-01-31", "2013-01-30"]),
                                            ("2013-02", ["2013-02-27", "2013-02-26"])]   # 本月不算
    store.write("v3me_tw", "2013-01", {"d": "2013-01-31", "s": {"2330": [100.0, 2.5e10], "1101": [30.0, 3e9]}})
    store.write("v3me_tp", "2013-01", {"d": "2013-01-31", "s": {"5347": [20.0, 1.6e9]}})
    store.write("v3me_tw", "2013-02", {"d": "2013-02-27", "s": {"1101": [40.0, 3e9]}})
    mx = v3data.me_caps()
    assert mx == {"2330": 2.5e12, "1101": 1.2e11, "5347": 3.2e10}
    store.write("mkt", "2013-03-14", {"q_tw": {"2330": [0, 0, 0, 101.0, 0, 0], "0050": [0, 0, 0, 50.0, 0, 0]},
                                      "q_tp": {"5347": [0, 0, 0, 21.0, 0, 0, 1.6e9]},
                                      "x_tw": {"2330": [70.0, 2.5e10]}})
    assert [c for c, _, _ in v3data.current_list()] == ["2330", "5347"]               # ETF 排除、市值由大到小


def test_market_v3_parsers():
    from arm.lab import market
    assert market.parse_mfi94u({"fields": ["日期", "指數"], "data": [["103/01/02", "12,724.76"], ["x", "1"]]}) == \
        {"2014-01-02": 12724.76}
    doc = {"tables": [{"fields": ["除權息日期", "代號", "名稱", "除權息前收盤價", "除權息參考價", "權值", "息值",
                                  "權值+息值", "權/息", "漲停價", "跌停價", "開始交易基準價", "減除股利參考價", "現金股利",
                                  "每仟股無償配股"],
                       "data": [["102/07/16", "5347", "世界", "35.90", "34.93", "0", "0.97", "0.97", "息", "", "", "",
                                 "", "0.97", "0"]]}]}
    assert market.parse_tp_exright(doc) == [["2013-07-16", "5347", 35.9, 34.93, 0.97, 0.0]]


def test_bt3d_panel_total_return_prices_and_month_end_caps(tmp_path, monkeypatch):
    from arm.lab import bt3d, store, trades
    monkeypatch.setattr(store, "LAB", tmp_path)
    t = ["2013-01-02", "2013-01-03", "2013-01-04", "2013-01-07", "2013-01-08", "2013-01-09", "2013-01-10",
         "2013-01-11", "2013-01-14", "2013-01-15", "2013-01-16", "2013-01-17"]
    n = len(t)
    monkeypatch.setattr(trades, "twdays", lambda: ["2012-12-28", *t, "2013-01-18"])                       # 日曆只看官方開盤日，到長歷史最後一天為止
    store.write_json("twii.json", {"q": {d: [100.0 + i, 0, 0, 101.0 + i] for i, d in enumerate(t)}, "m": []})
    px = lambda c, xs, v, val: store.write("v3px", c, {"m": "tw", "src": "twse", "t": t, **{k: xs for k in "ohlc"}, "v": [v] * n, "val": [val] * n})   # noqa: E731
    px("2330", [100] * n, 1, 1)
    px("1101", [10, 10] + [9.5] * (n - 2), 1000, 1e4)                                      # 1/04 除息：前收 10、參考價 9.5
    px("2311", [20, 20] + [19] * 3 + [38] * (n - 5), 5, 100.0)                             # 1/04 除息；1/09 減資：19 → 參考價 38
    store.write_json("unitchg.json", {"rows": [["2013-01-09", "2311", 19, 38, 0, "彌補虧損"]]})
    store.write("divtw", "2013", {"rows": [["2013-01-04", "2311", 1.0, "息", 20.0, 19.0],
                                          ["2013-01-04", "1101", 0.5, "息", 10.0, 9.5]]})
    store.write("v3me_tw", "2013-01", {"d": "2013-01-03", "s": {"1101": [10.0, 3e9], "2311": [20.0, 1e9]}})
    P = bt3d.Panel(codes=["1101", "2311", "9999"], min_days=3)
    assert P.codes == ["1101", "2311"] and P.T == n and P.idx[0] == 101.0 and P.idx_o[1] == 101.0
    assert P.s["1101"]["c"] == pytest.approx([9.5] * n)                         # 除息日沒有跳空
    assert P.s["2311"]["c"] == pytest.approx([38] * n)
    assert P.s["1101"]["o"][2] / P.s["1101"]["c"][1] == pytest.approx(1.0)     # 除息日開盤對前收（以參考價為基準）
    assert P.cap["1101"][:3] == [None, 3e10, 3e10]                             # 月底快照日之前沒有市值
    assert P.liq["2311"][8] is None and P.liq["2311"][9] == pytest.approx(100.0)   # 20 日均要有 10 個值
    assert P.liq["1101"][11] == pytest.approx(1e4) and bt3d.Panel(min_days=3).codes == P.codes      # 不指定代號：月底市值到過 40 億的才載入（2330 沒有月底資料）
    assert P.elig(10, 2.5e10, 0) == frozenset({"1101"})                       # packtest.Px 介面照用（2311 只有 200 億）


def test_bt3d_mops_cumulative_eps_to_quarterly(tmp_path, monkeypatch):
    from arm.lab import bt3d, store
    monkeypatch.setattr(store, "LAB", tmp_path)
    store.write("v3isq", "2014Q1", {"sii": {"2330": 1.85}, "otc": {"5347": 0.84}})
    store.write("v3isq", "2014Q2", {"sii": {"2330": 4.15}, "otc": {}})
    store.write("v3isq", "2014Q4", {"sii": {"2330": 10.18}, "otc": {"5347": 3.35}})   # 缺 Q3 → Q4 不算
    store.write("v3eps", "2330", {"eps": {"2013-12-31": 1.5, "2014-03-31": 1.9}})
    e = bt3d.load_eps()
    assert e["2330"] == {"2013-12-31": 1.5, "2014-03-31": 1.85, "2014-06-30": 2.3}  # 官方彙總表優先
    assert e["5347"] == {"2014-03-31": 0.84}


def test_grade3_forward_replaces_missing_oos():
    """第 6c 節：沒有樣本外資料的策略，前瞻滿期數且平均 >0 可代替樣本外（可到 A）；滿期數而為負＝反向 → C。"""
    sel = {"n": 40, "xe": 1.5, "t": 2.4, "drop5": 0.6}
    pay = {"n": 40, "ok": True, "win": 65, "m": 2.0, "ratio": 1.5}
    nb = {"n": 9, "pos": 9}
    g = bt3.grade3(sel, pay, 0.8, nb, fwd={"n": 3, "xe": 1.0})
    assert g["grade"] == "B" and "樣本外尚未驗證" in g["why"]                    # 前瞻未滿：最高 B
    assert bt3.grade3(sel, pay, 0.8, nb, fwd={"n": 10, "xe": 0.9})["grade"] == "A"  # 前瞻滿且 >0：代替樣本外
    g = bt3.grade3(sel, pay, 0.8, nb, fwd={"n": 10, "xe": -0.4})
    assert g["grade"] == "C" and any("前瞻反向" in w for w in g["why"])
    oos = {"n": 60, "xe": 0.5, "t": 0.6}                                           # 有樣本外：前瞻為負只是未達 A
    g = bt3.grade3(sel, pay, 0.8, nb, oos=oos, fwd={"n": 10, "xe": -0.4})
    assert g["grade"] == "B"



def test_low_drawdown_exception():
    """第 15 節：選股沒過、但扣成本後賺錢、年化少不到 3 個百分點、最大回落 ≤0.7 倍、報酬÷回落較好、
    成本加倍仍少不到 3 個百分點、鄰近 ≥5 組 → 最高 B；任一條不符就維持 C。"""
    pay = {"ok": True}
    side = lambda c, m, ec, em, ok=True: {"sel": {"n": 60}, "pay": {"ok": ok}, "acc": {"cagr": c, "mdd": m},
                                          "ew": {"cagr": ec, "mdd": em}}
    ins, oos = side(15.0, 20.0, 16.5, 35.0), side(12.0, 22.0, 13.0, 40.0)
    ld = bt3.low_dd(ins, oos, cagr2=14.0, nb_ok=(6, 9), n_min=10)
    assert ld["ok"] and round(ld["gap"], 1) == -1.5 and round(ld["ddr"], 2) == 0.57
    assert "低回落例外" in bt3.low_dd_why(ld) and "最高 B" in bt3.low_dd_why(ld)
    assert not bt3.low_dd(ins, side(12.0, 22.0, 13.0, 25.0), cagr2=14.0, nb_ok=(6, 9), n_min=10)["ok"]   # 樣本外回落 0.88 倍
    assert not bt3.low_dd(side(12.0, 20.0, 16.5, 35.0), oos, cagr2=11.0, nb_ok=(6, 9), n_min=10)["ok"]   # 少 4.5 個百分點
    assert not bt3.low_dd(ins, side(12.0, 22.0, 13.0, 40.0, ok=False), cagr2=14.0, nb_ok=(6, 9), n_min=10)["ok"]  # 樣本外沒賺
    assert not bt3.low_dd(ins, oos, cagr2=13.4, nb_ok=(6, 9), n_min=10)["ok"]                            # 成本加倍少 3.1
    assert not bt3.low_dd(ins, oos, cagr2=14.0, nb_ok=(4, 9), n_min=10)["ok"]                            # 鄰近只 4 組
    sd = bt3.low_dd_side({"cagr": 5.0, "mdd": 10.0}, {"cagr": 7.5, "mdd": 15.0})
    assert sd["ok"] and sd["calmar"] is True                                                             # 0.5 vs 0.5：相等算過
    assert bt3.low_dd_side({"cagr": 4.0, "mdd": 10.0}, {"cagr": 6.5, "mdd": 15.0})["calmar"] is False      # 0.40 < 0.43


def test_research_export_market_yearly_and_curve():
    """版面 v3（2026-10-15）：研究檔另給頁面「實際報酬」用的欄位——同一段持有期間的加權報酬指數（mk）、整段年化與
    最大回落（含同期大盤）、逐年報酬、策略與大盤的資金曲線（月底取樣）。只呈現，不參與評級。"""
    from arm.lab import bt3l

    class P:
        cal = ["2024-12-30", "2024-12-31", "2025-01-02", "2025-06-30", "2025-12-31", "2026-01-05", "2026-03-31"]
        ix = {d: i for i, d in enumerate(cal)}
        tr = [100.0, 100.0, None, 110.0, 120.0, 121.0, 132.0]          # 缺值取前一個有值的日子

    assert bt3l._trv(P, 2) == 100.0 and bt3l._trv(P, None) is None
    units = [{"d": "2024-12-31", "t": 1, "x": 3, "r": 5.0}, {"d": "2025-06-30", "t": 3, "x": 4, "r": -2.0}]
    d = bt3l._dist(units, P)
    assert d["avg"] == 1.5 and d["mk"] == round(((110 / 100 - 1) + (120 / 110 - 1)) / 2 * 100, 2)
    assert (d["d0"], d["d1"]) == ("2024-12-31", "2025-06-30")
    cv = [(1, 1.0), (3, 1.2), (4, 1.32), (5, 1.30), (6, 1.43)]
    y = bt3l._yearly(P, cv)
    assert [r[0] for r in y] == ["2025", "2026"] and y[0][1] == 32.0 and y[0][2] == 20.0 and y[1][3] == "2026-03-31"
    a = bt3l._acurve(P, cv)
    assert a["d"] == ["2024-12-31", "2025-06-30", "2025-12-31", "2026-01-05", "2026-03-31"] and a["t"][-1] == 1.32
    al = bt3l._all(P, cv)
    assert al["d0"] == "2024-12-31" and al["tr_cagr"] is not None and al["tr_mdd"] == 0.0


def test_month_end_market_cap_uses_the_share_count_of_that_day(monkeypatch):
    """上市配股：股價在除權日換了單位，月底快照的股數一到三個月後才跟上（2013 年起 1,190 個月底列，28 個因此跨過 50 億門檻）→ 讀的時候照官方倍數換，跟上了就停。"""
    from arm.lab import bt3d, store
    from arm.lab import packtest as PT
    caps = dict(bt3d.month_end_caps())
    assert abs(caps["2026-09-30"]["6669"] / 1.158e12 - 1) < 0.01                                   # 緯穎 9/2 除權，快照的股數還是舊的（3,884 億）
    monkeypatch.setattr(store, "_MEMO", {})
    monkeypatch.setattr(PT, "share_events", lambda: {c: [("2024-04-05", 0.8, 0.8)] for c in ("1101", "1102", "1105")})
    monkeypatch.setattr(PT, "cut_shares", lambda: {"1103": [("2024-04-20", 1.25)], "1104": [("2024-04-20", 1.25)]})
    monkeypatch.setattr(PT, "units", lambda: {})
    ms = [f"2024-{m:02d}" for m in range(1, 13)] + ["2025-01", "2025-02", "2025-03"]
    n = {"1101": [100] * 11 + [125] * 4,                       # 第 8 個月底才跟上
         "1102": [100] * 3 + [125] * 12,                       # 當月就跟上
         "1103": [100] * 4 + [80] * 11,                        # 減資：晚一個月
         "1104": [100] * 2 + [80] * 13,                        # 減資：停牌以前表就先換了（那個月底股價還是舊的）
         "1105": [100] * 15,                                   # 配股和註銷庫藏股抵掉了，一直沒動
         "1106": [100] * 6 + [10] * 3 + [100] * 6,             # 官方表少打一個零，三個月後改回來
         "1107": [100] * 2 + [1000] * 13}                      # 前兩個月才是打錯的那一邊（聯嘉投控）：不能反過來改之後的
    docs = [(ym, {"d": ym + "-28", "s": {c: [10.0, v[j]] for c, v in n.items()}}) for j, ym in enumerate(ms)]
    monkeypatch.setattr(PT.store, "load", lambda kind, **k: docs if kind == "v3me_tw" else [])
    got = {c: [round(x["s"][c][1], 6) for _, x in PT.me_load("v3me_tw")] for c in n}
    assert got == {"1101": [100] * 3 + [125] * 12, "1102": n["1102"], "1103": [100] * 3 + [80] * 12, "1104": [100] * 3 + [80] * 12, "1105": n["1105"],
                   "1106": [100] * 15, "1107": n["1107"]}
    assert docs[3][1]["s"]["1101"] == [10.0, 100]                                                  # 讀進來的原檔沒被改到
    docs[:] = docs[:6]                                                                             # 才過三個月、還沒跟上：還在等，先換
    monkeypatch.setattr(store, "_MEMO", {})
    assert [round(x["s"]["1101"][1], 6) for _, x in PT.me_load("v3me_tw")] == [100] * 3 + [125] * 3


def test_index_month_is_done_only_when_the_last_trading_day_is_in(tmp_path, monkeypatch):
    """指數月表：過完的月份只抓到前幾天，不能記成抓完（之後就永遠缺）。"""
    from arm.lab import market, store, trades, v3data
    monkeypatch.setattr(store, "LAB", tmp_path)
    monkeypatch.setattr(trades, "twdays", lambda: ["2024-05-30", "2024-05-31", "2024-06-03"])
    got = [{"2024-05-30": [1, 1, 1, 1]}, {"2024-05-30": [1, 1, 1, 1], "2024-05-31": [2, 2, 2, 2]}]
    monkeypatch.setattr(market, "taiex_month", lambda y, m: got.pop(0))
    assert v3data._index("twii.json", [(2024, 5)]) == 1 and store.read_json("twii.json")["m"] == []
    assert v3data._index("twii.json", [(2024, 5)]) == 1 and store.read_json("twii.json")["m"] == ["2024-05"]
