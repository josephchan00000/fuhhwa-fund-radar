"""2026-06 以前的股數變動（scripts/run_unit_old.py → data/lab/unit_old.json）與 Yahoo 漏換算的配股（scripts/fix_yahoo_stk.py）。"""
import bisect
import math

from arm.lab import store, trades
from scripts import fix_yahoo_stk as F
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


def test_yahoo_files_with_missed_stock_dividends_are_fixed_once():
    """牧德 2025-11-04 配股一成：Yahoo 只換算前一天 → 之前的價格也乘上倍數；換回當時成交價和官方的除權前收一樣，前後的漲跌不再假跌一成。"""
    R, miss = trades.Raw(), store.read_json("unit_old.json")["miss"]
    assert ["2025-11-04", "3563"] in [x[:2] for x in miss]
    for ex, c, k in miss:
        doc = store.read("v3px", c)
        assert [x[0] for x in doc["fx"]].count(ex) == 1
        i = bisect.bisect_left(doc["t"], ex)
        before = next(x[1] for x in R.ev[c] if x[0] == ex)
        assert abs(doc["c"][i - 1] * R.factor(c, doc["t"][i - 1])[0] / before - 1) < 0.002
        r = [doc["c"][j] / doc["c"][j - 1] for j in range(i - 12, i)]
        assert min(r) > 0.89 and max(r) < 1.11, (c, r)                                  # 漲跌停 10%
    assert store.read("yh", "3563")["fx"] and store.read("yhl", "3563")["fx"]


def test_start_finds_the_day_yahoo_began_adjusting(monkeypatch):
    class R:
        ev = {"9999": [("2025-01-10", 100.0)]}

        def doc(self, c):
            t = [f"2025-01-{d:02d}" for d in (2, 3, 6, 7, 8, 9, 10)]
            px = [104.0, 103.5, 101.0, 102.5, 100.5, 100.0, 91.0]                        # 當時成交價；1/8 起 Yahoo 先乘了 1/1.1
            c_ = [p if d < "2025-01-08" or d >= "2025-01-10" else round(p / 1.1, 4) for d, p in zip(t, px)]
            return {"t": t, "o": c_, "h": c_, "l": c_, "c": c_}

        def _meas(self, c):
            return ["2025-01-31"], [1.0], []
    assert F.start(R(), "9999", "2025-01-10", 1 / 1.1) == "2025-01-08"
