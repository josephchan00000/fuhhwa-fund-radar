"""剛收盤那一天的日線收盤是空值（2026-12-22 SPY、HYG、^VXN、美元指數）→ 用 meta 的收盤補；盤中不補。"""
import copy
from datetime import datetime
from zoneinfo import ZoneInfo

from arm import yahoobar as Y
from arm.lab import crashfetch, heatfetch as HF, heatfetch_us as HU, usbreadth, ussxdata, usstk

NY = ZoneInfo("America/New_York")


def ts(d, h, m=0):
    return int(datetime(2026, 12, d, h, m, tzinfo=NY).timestamp())


def doc(closes, live, at, px, days=(18, 21, 22), extra=None):
    q = {k: [None if c is None else c for c in closes] for k in ("open", "high", "low", "close")}
    q["volume"] = [None if c is None else 1000 for c in closes]
    return {"chart": {"result": [{"meta": {"exchangeTimezoneName": "America/New_York", "gmtoffset": -18000, "regularMarketPrice": px, "regularMarketTime": at,
                                           "regularMarketVolume": 777, "regularMarketDayHigh": px + 1, "regularMarketDayLow": px - 1,
                                           "currentTradingPeriod": {"regular": {"start": ts(live, 9, 30), "end": ts(live, 16)}}},
                                  "timestamp": [ts(d, 9, 30) for d in days],
                                  "indicators": {"quote": [q], "adjclose": [{"adjclose": list(closes)}]}}]}}


def test_fills_the_empty_close_after_the_session_ends():
    D = doc([700.0, 731.48, None], 22, ts(22, 16), 728.7)
    now = ts(22, 17)
    assert HU.parse_yahoo(copy.deepcopy(D), now)["2026-12-22"] == 728.7
    assert HU.parse_yahoo(copy.deepcopy(D), now, adj=True)["2026-12-22"] == 728.7
    assert crashfetch.parse_yahoo_volume(copy.deepcopy(D), now)["2026-12-22"] == 777
    assert HU.parse_yahoo_dv(copy.deepcopy(D), now)["2026-12-22"] == round(728.7 * 777)
    p = ussxdata.parse_chart(copy.deepcopy(D), now)
    assert p["d"][-1] == "2026-12-22" and p["c"][-1] == 728.7 and p["h"][-1] == 729.7 and p["l"][-1] == 727.7
    assert usstk.parse_chart_adj(copy.deepcopy(D), now)["2026-12-22"] == 728.7
    assert usbreadth.parse_chart(copy.deepcopy(D))["2026-12-22"][0] == 728.7


def test_previous_close_fills_the_hole_while_the_next_session_trades(monkeypatch):
    """美元指數幾乎整天都在交易，昨天那根一直是空值：從隔天開始查的 chartPreviousClose 就是昨天的收盤（實測 S&P 500 12/22＝7,318.07 和官方一樣）。"""
    import json
    D = doc([731.48, None, 729.5], 23, ts(23, 12), 729.5, days=(21, 22, 23))
    assert Y.holes(D["chart"]["result"][0], ts(23, 12)) == [1]
    assert Y.holes(doc([731.48, 728.7, 729.5], 23, ts(23, 12), 729.5, days=(21, 22, 23))["chart"]["result"][0], ts(23, 12)) == []
    one = doc([729.5], 23, ts(23, 12), 729.5, days=(23,))
    one["chart"]["result"][0]["meta"]["chartPreviousClose"] = 728.7
    got = {}
    monkeypatch.setattr(HU, "_get", lambda u, timeout=60: json.dumps(one if f"period1={ts(23, 0)}&" in u else D).encode())
    monkeypatch.setattr(HU.time, "time", lambda: ts(23, 12))
    monkeypatch.setattr(HU, "_merge", lambda n, s, new: got.update(new) or len(new))
    monkeypatch.setattr(HU.HD, "load", lambda n: {})                      # 不讀真的落檔：12/22 補回來以後，讀真檔的話「已經有值」就不查了
    HU.yahoo_us("us_dxy", "DX-Y.NYB")
    assert got == {"2026-12-21": 731.48, "2026-12-22": 728.7}
    got.clear()
    one["chart"]["result"][0]["timestamp"] = [ts(22, 9, 30)]              # 這次拿到的還是昨天的：前收是前天的，不能用
    HU.yahoo_us("us_dxy", "DX-Y.NYB")
    assert got == {"2026-12-21": 731.48}
    # 隔天收盤以後才第一次跑也補得到（不再只看前一天）；已經有值的那天不再查
    one["chart"]["result"][0]["timestamp"] = [ts(23, 9, 30)]
    monkeypatch.setattr(HU.time, "time", lambda: ts(23, 18))
    got.clear()
    HU.yahoo_us("us_dxy", "DX-Y.NYB")
    assert got == {"2026-12-21": 731.48, "2026-12-22": 728.7, "2026-12-23": 729.5}
    monkeypatch.setattr(HU.HD, "load", lambda n: {"2026-12-22": 728.7})
    got.clear()
    HU.yahoo_us("us_dxy", "DX-Y.NYB")
    assert "2026-12-22" not in got


def test_previous_close_is_only_used_for_us_stocks_and_indexes():
    """台灣加權指數查回來的前收是錯的（12/22 官方 38,667.49，Yahoo 給 38,437.4）、期貨會拿到當天自己的 → 不補。"""
    r = doc([731.48, None, 729.5], 23, ts(23, 12), 729.5, days=(21, 22, 23))["chart"]["result"][0]
    assert Y.holes(r, ts(23, 12)) == [1]
    r["meta"]["symbol"] = "GC=F"
    assert Y.holes(r, ts(23, 12)) == []
    r["meta"].update(symbol="^TWII", exchangeTimezoneName="Asia/Taipei")
    assert Y.holes(r, ts(23, 12)) == []


def test_missing_bar_is_appended():
    D = doc([700.0, 731.48], 22, ts(22, 16), 728.7, days=(18, 21))
    assert HU.parse_yahoo(D, ts(22, 17)) == {"2026-12-18": 700.0, "2026-12-21": 731.48, "2026-12-22": 728.7}


def test_taipei_dates_stay_on_the_us_day(monkeypatch):
    """market.yahoo_hist_from 用台北日期：補上的那一根不能變成隔天（收盤 16:00 紐約＝台北隔天 05:00）。"""
    import json
    from arm.lab import market as M
    for D in (doc([700.0, 731.48], 22, ts(22, 16), 728.7, days=(18, 21)), doc([700.0, 731.48, None], 22, ts(22, 16), 728.7)):
        monkeypatch.setattr(M, "get_bytes", lambda *a, D=D, **k: json.dumps(D).encode())
        got = M.yahoo_hist_from("HYG", "2026-12-01")
        assert list(got) == ["2026-12-18", "2026-12-21", "2026-12-22"] and got["2026-12-22"][3] == 728.7


def test_never_fills_while_trading_or_overwrites():
    for now in (ts(22, 12), ts(22, 16, 5)):                          # 盤中、剛收盤 15 分鐘內
        D = doc([700.0, 731.48, None], 22, ts(22, 12), 728.7)
        assert "2026-12-22" not in HU.parse_yahoo(D, now)
    D = doc([700.0, 731.48, 728.7], 22, ts(22, 16), 999.0)
    assert HU.parse_yahoo(D, ts(22, 17))["2026-12-22"] == 728.7      # 日線本來就有的不動
    D = doc([731.48, None, 729.5], 23, ts(23, 12), 729.5, days=(21, 22, 23))
    assert HU.parse_yahoo(D, ts(23, 12)) == {"2026-12-21": 731.48}   # 隔天盤中：最新價是今天的，不能拿來補昨天
    assert Y.fill_last(None) is None and Y.fill_last({"meta": {}}) == {"meta": {}}


def test_holes_keep_the_old_value_scaled():
    old = {"2026-12-18": 100.0, "2026-12-21": 102.0, "2026-12-22": 101.0}
    new = {"2026-12-18": 99.0, "2026-12-21": 100.98, "2026-12-23": 103.0}      # 12/23 除息 1%：整段改寫、12/22 是空值
    got = HF.fill_holes(old, new)
    assert list(got) == ["2026-12-18", "2026-12-21", "2026-12-22", "2026-12-23"] and abs(got["2026-12-22"] - 101 * 0.99) < 1e-6
    assert HF.fill_holes({}, new) == new and HF.fill_holes(old, {"2026-12-23": 1.0}) == {"2026-12-23": 1.0}


def test_fill_prev_scales_the_adjusted_close():
    """用前收補的那一天，還原收盤要跟著換算：今天除息 2 元，Yahoo 已把昨天以前的還原收盤都乘 0.98；補 100 的還原收盤是 98，不是 100。"""
    import json
    one = json.dumps({"chart": {"result": [{"meta": {"exchangeTimezoneName": "America/New_York", "chartPreviousClose": 100.0,
                                                     "currentTradingPeriod": {"regular": {"start": ts(23, 9, 30), "end": ts(23, 16)}}},
                                            "timestamp": [ts(23, 9, 30)], "indicators": {"quote": [{"close": [98.5]}]}}]}}).encode()
    D = doc([99.0, None, 98.5], 23, ts(23, 12), 98.5, days=(21, 22, 23))
    r = D["chart"]["result"][0]
    r["indicators"]["adjclose"] = [{"adjclose": [97.02, None, 98.5]}]
    r["events"] = {"dividends": {"x": {"date": ts(23, 9, 30), "amount": 2.0}}}
    assert Y.fill_prev(r, "HYG", ts(23, 12), lambda u: one) == [("2026-12-22", 100.0)]
    assert r["indicators"]["quote"][0]["close"][1] == 100.0 and round(r["indicators"]["adjclose"][0]["adjclose"][1], 6) == 98.0
    assert Y.fill_prev(r, "HYG", ts(23, 12), lambda u: one) == []                                    # 補好了就沒有洞


def test_added_bar_keeps_the_local_clock_across_winter_time():
    """紐約 00:00 起算的商品：10/30 之後補 11/2（11/1 換冬令時間），不能掉到 11/1。"""
    from datetime import datetime
    from zoneinfo import ZoneInfo
    ny = ZoneInfo("America/New_York")
    t = int(datetime(2026, 10, 30, tzinfo=ny).timestamp())
    got = Y._same_clock({"exchangeTimezoneName": "America/New_York"}, t, datetime(2026, 11, 2).date())
    assert datetime.fromtimestamp(got, ny) == datetime(2026, 11, 2, tzinfo=ny)


def test_no_hole_on_a_us_holiday():
    """美元指數在美股休市日可能有一根空值：那天本來就沒有收盤，不能用前收造一天出來。"""
    from datetime import datetime
    from zoneinfo import ZoneInfo
    ny = ZoneInfo("America/New_York")
    at = lambda d, h=9: int(datetime(2026, 11, d, h, tzinfo=ny).timestamp())      # noqa: E731
    r = {"meta": {"exchangeTimezoneName": "America/New_York", "currentTradingPeriod": {"regular": {"start": at(27), "end": at(27, 16)}}},
         "timestamp": [at(25), at(26), at(27)], "indicators": {"quote": [{"close": [100.0, None, 101.0]}]}}
    assert Y.holes(r, at(27, 12)) == []                                                               # 11/26 感恩節


def test_etf_holding_still_has_a_change_when_the_day_before_was_empty(monkeypatch):
    """12/22 的收盤整天是空值：12/23 收盤後 ETF 裡的美股要有漲跌（以前只有收盤、沒有漲跌）；查不到就照舊只給收盤。"""
    import json
    from arm.connectors import yahooq as Q
    D = doc([731.48, None, 729.5], 23, ts(23, 16), 729.5, days=(21, 22, 23))["chart"]["result"][0]
    D["meta"]["currency"] = "USD"
    one = doc([729.5], 23, ts(23, 16), 729.5, days=(23,))
    one["chart"]["result"][0]["meta"]["chartPreviousClose"] = 728.7
    asked = []
    monkeypatch.setattr(Q, "_chart", lambda sym: copy.deepcopy(D))
    monkeypatch.setattr(Q, "get_bytes", lambda u, **k: asked.append(u) or json.dumps(one).encode())
    out, pend, st = Q.fetch_foreign_on({"MU US"}, "2026-12-23", ts(23, 17))
    assert (out["MU US"]["close"], out["MU US"]["change"]) == (729.5, 0.8) and len(asked) == 1
    out, pend, _ = Q.fetch_foreign_on({"MU US"}, "2026-12-24", ts(23, 17))                  # 隔天的還沒收盤：下面小字也要有
    assert pend["MU US"] == ["2026-12-23", 0.11]

    def down(u, **k):
        raise OSError("timed out")
    monkeypatch.setattr(Q, "get_bytes", down)
    out, _, _ = Q.fetch_foreign_on({"MU US"}, "2026-12-23", ts(23, 17))
    assert (out["MU US"]["close"], out["MU US"]["change"]) == (729.5, None)
