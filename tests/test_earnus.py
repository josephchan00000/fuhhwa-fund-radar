"""美股財報季（arm/lab/earnusdata.py 抓、arm/lab/earnus.py 算；規格 arm/lab/ernusspec.py VER 2）。
假資料照 2026-11-20 資料探針（scripts/probe_earnus.py）印出來的 Yahoo、那斯達克格式。"""
import json
from datetime import datetime, timezone

from arm.lab import earnus as E
from arm.lab import earnusdata as D
from arm.lab import ernusspec as S


def _ts(s):                                                   # 美東時間字串 → Yahoo 的 {"raw": 秒}
    from zoneinfo import ZoneInfo
    return {"raw": int(datetime.fromisoformat(s).replace(tzinfo=ZoneInfo("America/New_York")).timestamp())}


def _qs():
    """CROX 的樣子：第三季 10/29 盤前 07:00 公布。"""
    ch = [{"date": "4Q2025", "actual": {"raw": 2.29}, "estimate": {"raw": 1.91358}, "periodEndDate": {"fmt": "2025-12-31"},
           "reportedDate": _ts("2026-02-12T07:00")},
          {"date": "3Q2026", "actual": {"raw": 3.69}, "estimate": {"raw": 3.30948}, "periodEndDate": {"fmt": "2026-09-30"},
           "reportedDate": _ts("2026-10-29T07:00")}]
    fc = [{"date": "4Q2025", "revenue": {"raw": 957640000}, "earnings": {"raw": 105165000}},
          {"date": "3Q2026", "revenue": {"raw": 1042583000}, "earnings": {"raw": 216755000}}]
    return {"quoteSummary": {"result": [{
        "earnings": {"earningsChart": {"quarterly": ch}, "financialsChart": {"quarterly": fc}},
        "earningsHistory": {"history": [{"quarter": {"fmt": "2026-06-30"}, "epsActual": {"raw": 4.55}, "epsEstimate": {"raw": 4.34798}}]},
        "earningsTrend": {"trend": [{"period": "0q", "endDate": "2026-12-31",
                                     "earningsEstimate": {"avg": {"raw": 3.39596}, "numberOfAnalysts": {"raw": 13}},
                                     "revenueEstimate": {"avg": {"raw": 1033356450}, "numberOfAnalysts": {"raw": 12}}}]},
        "calendarEvents": {"earnings": {"earningsDate": [{"fmt": "2027-02-11"}], "isEarningsDateEstimate": True}},
        "incomeStatementHistoryQuarterly": {"incomeStatementHistory": [
            {"endDate": {"fmt": "2026-06-30"}, "totalRevenue": {"raw": 1179468000}, "grossProfit": {"raw": 0}}]}}]}}


def test_revenue_moves_to_operating_revenue_when_total_is_empty():
    """2026-12-23 起 Yahoo 的 quarterlyTotalRevenue 整批是空的，同樣的數字在 quarterlyOperatingRevenue。"""
    pt = lambda d, v: {"asOfDate": d, "periodType": "3M", "reportedValue": {"raw": v}}      # noqa: E731
    o = {"timeseries": {"result": [{"meta": {"type": ["quarterlyTotalRevenue"]}, "quarterlyTotalRevenue": [pt("2026-06-30", 11)]},
                                   {"meta": {"type": ["quarterlyOperatingRevenue"]}, "quarterlyOperatingRevenue": [pt("2026-06-30", 9), pt("2026-09-30", 12)]},
                                   {"meta": {"type": ["quarterlyNetIncome"]}, "quarterlyNetIncome": [pt("2026-09-30", 3)]}]}}
    assert D.parse_ts(o) == {"2026-06-30": {"rev": 11, "op": 9}, "2026-09-30": {"ni": 3, "op": 12}}


def test_which_revenue_can_be_used():
    """規格第 6 點（VER 3、4）：Visa 的「營業收入」不是總營收（15,615，證監會與分析師都是 12,139）→ 不能拿來否決證監會、也不能拿來算；
    證監會的項目只有一部分收入（比每一種口徑都少）→ 整家不用；房貸公司的負數不算年增。"""
    E9, A9 = "2026-09-30", "2025-09-30"
    q = lambda rev: {E9: {"rt": "2026-10-28T16:05", "rev": rev}}      # noqa: E731
    ts = {E9: {"op": 15615}, A9: {"op": 13796}}
    sec = lambda t, a, b: {"rev": {t: {E9: a}}, "ly": {t: {E9: b}}}      # noqa: E731
    X, Y = "RevenueFromContractWithCustomerExcludingAssessedTax", "InterestIncomeExpenseNet"
    assert E.pair({"q": q(12139), "ts": ts, "sec": sec(X, 12139, 10724)}, E9, "rev") == (12139, 10724, "sec")
    assert E.pair({"q": q(12139), "ts": ts}, E9, "rev") == (12139, None, "ych")                       # 差 29%：營業收入不能用
    ok = {E9: {"op": 5598}, A9: {"op": 5000}}
    assert E.pair({"q": q(5676), "ts": ok, "sec": sec(Y, 1423, 1300)}, E9, "rev") == (5598, 5000, "yts")      # 銀行的淨利息收入只是一部分
    assert E.pair({"q": q(1697), "ts": {E9: {"op": 1572}, A9: {"op": 1360}}, "sec": sec(X, 1572, 1360)}, E9, "rev")[2] == "sec"      # 分析師看預訂金額，比財報多
    reit = {"q": q(544), "ts": {E9: {"op": -931}, A9: {"op": 886}}}
    assert E.pair(reit, E9, "rev") == (544, None, "ych") and E.rev_yoy(-931, 886) is None and E.rev_yoy(886, -1) is None
    assert E.pair({**reit, "sec": sec(Y, 544, 400)}, E9, "rev") == (544, 400, "sec") and E.rev_yoy(544, 400) == 36.0
    old = {"q": q(544), "sec": {"rev": {Y: {"2024-09-30": 544}}, "ly": {Y: {E9: 1}}}}
    assert E.pair(old, E9, "rev") == (544, None, "ych")                                               # 沒有任何一季可以對的項目不用


def test_bad_operating_revenue_quarter_is_not_used():
    """美國銀行 2025 第四季：Yahoo 營業收入 31,180，證監會與分析師都是 28,367。一月中 10-K 還沒送：分析師口徑兩邊都有就用它；沒有的話那一季不用。"""
    e = {"2025-12-31": 28367, "2026-03-31": 27400, "2026-06-30": 27900, "2026-09-30": 29958, "2026-12-31": 31204}
    q = {k: {"rt": k + "T08:00", "rev": v} for k, v in e.items()}
    ts = {k: {"op": 31180 if k == "2025-12-31" else v} for k, v in e.items()}
    assert E.pair({"q": q, "ts": ts}, "2026-12-31", "rev") == (31204, 28367, "ych")
    q.pop("2025-12-31")
    q["2025-12-31"] = {"rt": "2026-01-14T06:45"}                                                      # 分析師口徑沒有去年那一季的營收
    assert E.pair({"q": q, "ts": ts}, "2026-12-31", "rev")[2] == "yts"                                # 沒得對：只能用
    low = {k: {"op": round(v * (0.94 if k == "2026-12-31" else 0.97))} for k, v in e.items()}             # 一直少 3%、這一季少 6%：算法不同，不是壞掉
    assert "2026-12-31" in E.rev_sources({"q": q, "ts": low})[-1][1]
    ts["2026-06-30"]["op"] = 25800                                                                    # 差 7.5%：只丟那一季
    assert "2026-06-30" not in E.rev_sources({"q": q, "ts": ts})[-1][1]


def test_own_filing_edge_cases():
    """第二輪審查：別份財報只寫到去年那一欄，不能把那一季蓋成重編過的；同一天補送兩季兩季都要有；起日差一天、又重編過，去年同季拿新的；更正版照更正的。"""
    q = lambda a, z, v, f, form="10-Q": [a, z, v, f, form]      # noqa: E731
    base = [q("2024-07-01", "2024-09-30", 80, "2024-10-30"), q("2025-07-01", "2025-09-30", 100, "2025-10-30")]
    assert D._own([*base, q("2025-07-01", "2025-09-30", 70, "2026-10-30")])["2025-09-30"] == (100, 80)
    assert D._own([*base, q("2025-07-01", "2025-09-30", 101, "2025-12-01", "10-Q/A")])["2025-09-30"] == (101, 80)
    two = D._own([q("2026-01-01", "2026-03-31", 10, "2026-08-01"), q("2026-04-01", "2026-06-30", 12, "2026-08-01")])
    assert two == {"2026-03-31": (10, None), "2026-06-30": (12, None)}
    x = D._own([*base, q("2025-06-30", "2025-09-30", 64, "2026-10-30"), q("2026-07-01", "2026-09-30", 105, "2026-10-30")])
    assert x["2026-09-30"] == (105, 64)


def test_two_quarters_are_compared_with_the_analyst_number_directly():
    q = {"2026-06-30": {"rt": "2026-07-28T16:05", "rev": 100}, "2026-09-30": {"rt": "2026-10-28T16:05", "rev": 100}}
    ts = {"2025-09-30": {"op": 90}, "2026-06-30": {"op": 100}, "2026-09-30": {"op": 109.9}}
    assert "2026-09-30" not in E.rev_sources({"q": q, "ts": ts})[-1][1]


def test_renamed_revenue_tag_is_checked_against_the_new_one():
    """Alphabet 2025 第二季起營收改用 Revenues：舊名稱那幾季比 Yahoo 的資料早，用新名稱寫的去年同季對得上就能用；只有一部分的還是不用。"""
    X, R = "RevenueFromContractWithCustomerExcludingAssessedTax", "Revenues"
    raw = lambda v: {"q": {"2026-06-30": {"rt": "2026-07-28T16:05", "rev": 119796}},      # noqa: E731
                     "sec": {"rev": {X: {"2024-06-30": v, "2025-03-31": 90234}, R: {"2025-06-30": 96428, "2026-06-30": 119796}},
                             "ly": {X: {"2025-03-31": 80539}, R: {"2025-06-30": 84742, "2026-06-30": 96428}}}}
    assert E.pair(raw(84742), "2025-03-31", "rev") == (90234, 80539, "sec")
    assert E.pair(raw(60000), "2025-03-31", "rev")[1] is None


def test_each_quarter_uses_its_own_filing():
    """賣掉一塊業務之後重編：APP 2025-03 那一季拿重編過的 1,159 比沒重編的 1,058，寫成 +9.5%；用那一季自己的財報是 1,484 比 1,058＝+40%。"""
    u = lambda rows: {"facts": {"us-gaap": {"Revenues": {"units": {"USD": [dict(zip(("start", "end", "val", "filed", "form"), r)) for r in rows]}}}}}  # noqa: E731
    x = D.parse_sec(u([("2024-01-01", "2024-03-31", 1058, "2024-05-08", "10-Q"),
                       ("2024-01-01", "2024-03-31", 1058, "2025-05-07", "10-Q"), ("2025-01-01", "2025-03-31", 1484, "2025-05-07", "10-Q"),
                       ("2025-01-01", "2025-03-31", 1159, "2026-05-06", "10-Q"), ("2026-01-01", "2026-03-31", 1900, "2026-05-06", "10-Q")]))
    assert x["rev"]["Revenues"] == {"2024-03-31": 1058, "2025-03-31": 1484, "2026-03-31": 1900}
    assert x["ly"]["Revenues"] == {"2025-03-31": 1058, "2026-03-31": 1159}
    # 第四季＝全年 − 前三季：年報把去年重編了、去年前三季還是舊的 → 減出來的兩個數字都不對，那一季不要；沒有重編就照減
    q3 = [("2024-01-01", "2024-09-30", 76, "2024-10-30", "10-Q"), ("2024-01-01", "2024-12-31", 102, "2025-02-25", "10-K"),
          ("2024-01-01", "2024-09-30", 76, "2025-10-30", "10-Q"), ("2025-01-01", "2025-09-30", 81, "2025-10-30", "10-Q"), ("2025-01-01", "2025-12-31", 112, "2026-02-25", "10-K")]
    good = D.parse_sec(u([*q3, ("2024-01-01", "2024-12-31", 102, "2026-02-25", "10-K")]))
    assert good["rev"]["Revenues"] == {"2024-12-31": 26, "2025-12-31": 31} and good["ly"]["Revenues"] == {"2025-12-31": 26}
    bad = D.parse_sec(u([*q3, ("2024-01-01", "2024-12-31", 105, "2026-02-25", "10-K")]))
    assert bad["rev"]["Revenues"] == {"2024-12-31": 26} and not bad["ly"]


def test_sec_revenue_survives_a_renamed_profit_tag():
    """萬事達卡的淨利 2014 起不用 NetIncomeLoss：營收照收，舊的淨利不要；最新一季有營收就不再每天重抓。"""
    row = lambda a, z, v, f: {"start": a, "end": z, "val": v, "filed": f, "form": "10-Q"}      # noqa: E731
    doc = {"facts": {"us-gaap": {"Revenues": {"units": {"USD": [row("2025-07-01", "2025-09-30", 8602, "2025-10-30"), row("2026-07-01", "2026-09-30", 9807, "2026-10-29")]}},
                                 "NetIncomeLoss": {"units": {"USD": [row("2018-01-01", "2018-03-31", 5, "2018-05-01")]}}}}}
    x = D.parse_sec(doc)
    assert x == {"rev": {"Revenues": {"2025-09-30": 8602, "2026-09-30": 9807}}, "ni": {}, "ly": {"Revenues": {"2026-09-30": 8602}}}
    q = {"2026-09-30": {"rt": "2026-10-29T08:04", "rev": 9807, "ni": 4628}}
    assert not D.sec_need({"q": q, "sec": x, "cik": 7, "sec_at": "2026-10-30"}, "2026-12-01T09:00")
    assert E.pair({"q": q, "sec": x}, "2026-09-30", "rev") == (9807, 8602, "sec")


def test_parse_quote_summary():
    o = D.parse_qs(_qs())
    q = o["q"]
    assert q["2026-09-30"] == {"rt": "2026-10-29T07:00", "ea": 3.69, "ee": 3.3095, "rev": 1042583000, "ni": 216755000}
    assert q["2026-06-30"] == {"ea": 4.55, "ee": 4.348, "rev": 1179468000}       # earningsHistory 補 EPS、損益表補營收
    assert o["q0"] == {"end": "2026-12-31", "e": 3.396, "en": 13, "r": 1033356450, "rn": 12}
    assert o["ed"] == ["2027-02-11"] and o["ede"] is True


def test_parse_timeseries_and_merge():
    ts = D.parse_ts({"timeseries": {"result": [
        {"meta": {"type": ["quarterlyTotalRevenue"]}, "quarterlyTotalRevenue": [
            {"asOfDate": "2025-09-30", "periodType": "3M", "reportedValue": {"raw": 996301000.0}}, None]},
        {"meta": {"type": ["quarterlyNetIncome"]}, "quarterlyNetIncome": [
            {"asOfDate": "2025-09-30", "periodType": "3M", "reportedValue": {"raw": 145816000.0}},
            {"asOfDate": "2025-12-31", "periodType": "3M", "reportedValue": {"raw": 999.0}}]}]}})
    assert ts == {"2025-09-30": {"rev": 996301000.0, "ni": 145816000.0}, "2025-12-31": {"ni": 999.0}}
    m = D.merge_q({"2025-06-30": {"rev": 1}}, D.parse_qs(_qs())["q"], ts)
    assert m["2025-12-31"]["ni"] == 105165000                 # 季資料只補缺的
    assert list(m)[0] == "2025-06-30" and len(m) == 5


def test_snapshot_freezes_after_report():
    q0 = {"end": "2026-12-31", "e": 3.4, "en": 13, "r": 1.03e9, "rn": 12}
    sn = D.snapshot({}, {}, q0, "2026-11-19", "2026-11-20T05:00")
    assert sn["2026-12-31"]["r"] == 1.03e9 and sn["2026-12-31"]["d"] == "2026-11-19"
    q = {"2026-12-31": {"rt": "2027-02-11T07:00"}}
    sn2 = D.snapshot(sn, q, dict(q0, r=1.1e9), "2027-02-11", "2027-02-11T08:00")
    assert sn2["2026-12-31"]["r"] == 1.03e9                    # 公布時間過了：不改


def test_events_window_and_p1m():
    ds = [f"2026-10-{d:02d}" for d in (23, 24, 27, 28, 29, 30)] + ["2026-11-02", "2026-11-03"]
    cs = [100, 101, 102, 119.69, 150.52, 151, 150, 149]
    q = {"2026-09-30": {"rt": "2026-10-29T07:00"}}
    ev = D.events({}, q, ds, cs)
    assert ev["2026-09-30"][0] == ["2026-10-24", 101] and ev["2026-09-30"][-1] == ["2026-11-03", 149]
    assert D.events(ev, q, ds[:2], cs[:2]) == ev              # 後面湊齊了：不再改
    assert D.p1m(ds, cs) is None and D.p1m(list(range(30)), list(range(1, 31)))[1] == [8, 9]


def test_nq_need_and_keep():
    S_ = {"CROX": {"q": {"2026-09-30": {"rt": "2026-10-29T07:00"}}}}
    assert D.nq_need(S_, {}, [], "2026-11-20") == ["2026-10-29", "2026-10-30"]
    assert D.nq_need(S_, {}, ["2026-10-29", "2026-10-30"], "2026-11-20") == []
    assert D.nq_need(S_, {"2026-10-29": {"CROX": [None, 3.3, 9, "Sep/2026"]}}, ["2026-10-29", "2026-10-30"], "2026-10-31") == ["2026-10-29"]
    assert D.nq_keep([["BRK/B", 1.0, 0.9, 3, "Sep/2026"], ["XYZ", 1, 1, 1, ""]], {"BRK.B"}) == {"BRK.B": [1.0, 0.9, 3, "Sep/2026"]}


def _facts():
    """證監會 companyfacts 的樣子：今年第三季、去年第三季（去年那次先寫 1,000，今年的 10-Q 重編成 990）、全年與前三季（第四季用減的）。"""
    u = lambda rows: {"units": {"USD": [dict(zip(("start", "end", "val", "filed", "form"), r)) for r in rows]}}  # noqa: E731
    return {"facts": {"us-gaap": {
        "Revenues": u([("2025-07-01", "2025-09-30", 1000, "2025-10-30", "10-Q"), ("2025-07-01", "2025-09-30", 990, "2026-10-30", "10-Q"),
                       ("2026-07-01", "2026-09-30", 1188, "2026-10-30", "10-Q"),
                       ("2025-01-01", "2025-09-30", 3000, "2025-10-30", "10-Q"), ("2025-01-01", "2025-12-31", 4100, "2026-02-20", "10-K")]),
        "NetIncomeLoss": u([("2025-07-01", "2025-09-30", 146, "2025-10-30", "10-Q"), ("2026-07-01", "2026-09-30", 217, "2026-10-30", "10-Q")])}}}


def test_sec_latest_numbers_and_need():
    x = D.parse_sec(_facts())
    assert x["rev"]["Revenues"] == {"2025-09-30": 1000, "2025-12-31": 1100, "2026-09-30": 1188}      # 每一季用自己那份財報寫的；第四季＝全年−前三季
    assert x["ly"] == {"Revenues": {"2026-09-30": 990}, "ni": {"2026-09-30": 146}}                    # 去年同季用今年這份重編過的
    assert x["ni"] == {"2025-09-30": 146, "2026-09-30": 217} and D.parse_sec({"facts": {}}) is None
    q = {"2026-09-30": {"rt": "2026-10-29T07:00"}}
    assert D.sec_need({"q": q}, "2026-10-30T09:00")                                              # 沒看過
    assert not D.sec_need({"q": q, "sec": x, "cik": 7, "sec_at": "2026-10-30"}, "2026-12-01T09:00")       # 最新那一季有了
    old = {"rev": {}, "ni": {"2026-06-30": 1}}
    assert D.sec_need({"q": q, "sec": old, "cik": 7, "sec_at": "2026-10-29"}, "2026-10-30T09:00")   # 新的一季還沒有：每天看
    assert D.sec_need({"q": q, "sec": {"rev": {}, "ni": x["ni"]}, "cik": 7, "sec_at": "2026-10-30"}, "2026-12-01T09:00")   # 舊格式（沒有 ly）：重抓
    assert not D.sec_need({"q": q, "sec": old, "cik": 7, "sec_at": "2026-10-30"}, "2026-10-30T20:00")   # 今天看過了
    assert not D.sec_need({"q": q, "cik": 0, "sec_at": "2026-10-28"}, "2026-10-30T09:00")            # 查不到編號：隔 7 天再看
    assert D.sec_need({"q": q, "cik": 0, "sec_at": "2026-10-20"}, "2026-10-30T09:00")


def test_yoy_uses_one_source():
    """VER 1 的錯：這一季用分析師口徑（扣掉轉付費用 712）、去年用財報口徑（1,142）→ −37.6%；實際 1,359 對 1,142＝+19%。"""
    E9, A9 = "2026-09-30", "2025-09-30"
    q = {E9: {"rt": "2026-10-30T08:30", "ea": 3, "ee": 2.8, "rev": 712, "ni": 300}, A9: {"rev": 1142, "ni": 250}}      # 去年那一列沒有公布時間＝舊檔混進來的財報口徑
    sec = {"rev": {"Revenues": {E9: 1359}}, "ni": {E9: 300}, "ly": {"Revenues": {E9: 1142}, "ni": {E9: 250}}}
    assert E.pair({"q": q, "sec": sec}, E9, "rev") == (1359, 1142, "sec")
    assert E.pair({"q": q}, E9, "rev") == (712, None, "ych")                                      # 湊不齊：不算，不拿兩種口徑硬比
    r = E.company("CBOE", {"q": q, "sec": sec}, {}, E9, "2026-11-19T20:00")
    assert r["rev"] == 1359 and r["rev_yoy"] == 19.0 and r["rev_a"] == 712 and r["ni_yoy"] == 20.0 and r["rev_src"] == "sec"
    # 證監會的項目只是一部分收入（合約收入 6,100，財報總收入 6,701）→ 改用 Yahoo 財報口徑
    part = {"q": q, "ts": {E9: {"rev": 6701}, A9: {"rev": 6000}}, "sec": {"rev": {"RevenueFromContractWithCustomerIncludingAssessedTax": {E9: 6100, A9: 5800}}, "ni": {},
            "ly": {"RevenueFromContractWithCustomerIncludingAssessedTax": {E9: 5800}}}}
    assert E.pair(part, E9, "rev") == (6701, 6000, "yts")
    # 期末日差幾天（公司自己的季底）照樣對得到；8 季裡同一季不重複
    s2 = {"q": {"2026-10-31": {"rt": "2026-12-01T16:05", "rev": 5}}, "sec": {"rev": {"Revenues": {"2026-11-01": 5, "2025-11-02": 4}}, "ni": {"2026-11-01": 1, "2025-11-02": 1}, "ly": {"Revenues": {"2026-11-01": 4}}}}
    assert E.pair(s2, "2026-10-31", "rev") == (5, 4, "sec") and E.quarters(s2, "2026-10-31") == ["2025-11-02", "2026-10-31"]


def test_update_writes_once_per_close(tmp_path):
    p = tmp_path / "raw.json"
    now = datetime(2026, 11, 20, 0, 30, tzinfo=timezone.utc)                       # 美東 11/19 19:30，收盤後
    calls = []

    def fetch(Y, c, at, now_):
        calls.append(c)
        return c, {"qs": D.parse_qs(_qs()), "ts": {}, "ds": ["2026-10-28", "2026-10-29"], "cs": [119.69, 150.52]}, "ok"

    def nq(d):
        return d, ([["CROX", 3.69, 3.31, 9, "Sep/2026"]] if d == "2026-10-29" else []), "ok"
    sec = {"email": "a@b.c", "tickers": lambda e: {"CROX": 7}, "facts": lambda cik, e: _facts()}
    st = D.update(["CROX"], now=now, Y=object(), fetch=fetch, nq_fetch=nq, sec_fetch=sec, path=p, made="2026-11-20")
    assert st["ok"] == 1 and st["changed"] and calls == ["CROX"]
    doc = json.loads(p.read_text())
    assert doc["at"] == "2026-11-19" and doc["nq"] == {"2026-10-29": {"CROX": [3.69, 3.31, 9, "Sep/2026"]}}
    assert "2026-12-31" in doc["s"]["CROX"]["snap"] and doc["s"]["CROX"]["ev"]["2026-09-30"][-1] == ["2026-10-29", 150.52]
    assert doc["s"]["CROX"]["cik"] == 7 and doc["s"]["CROX"]["sec"]["ni"]["2026-09-30"] == 217 and doc["s"]["CROX"]["ts"] == {}
    st2 = D.update(["CROX"], now=now, Y=object(), fetch=fetch, nq_fetch=nq, sec_fetch=sec, path=p, made="2026-11-20")
    assert "skip" in st2 and calls == ["CROX"]                 # 同一個收盤不再抓
    go = lambda *a: D.update(["CROX"], now=datetime(*a, tzinfo=timezone.utc), Y=object(), fetch=fetch, nq_fetch=nq, sec_fetch=sec, path=p, made="2026-12-25")   # noqa: E731
    go(2026, 12, 24, 21, 13)                                   # 紐約 16:13（冬天清晨那班）：先用
    assert json.loads(p.read_text())["at"] == "2026-12-24" and json.loads(p.read_text())["s"]["CROX"]["pre"] == 1 and len(calls) == 2
    go(2026, 12, 25, 7, 40)                                    # 過了 17:00 再抓一次，之後不再抓
    go(2026, 12, 25, 12, 0)
    assert "pre" not in json.loads(p.read_text())["s"]["CROX"] and len(calls) == 3


def test_quarter_mapping_and_season():
    assert E.cq("2026-10-31") == "2026-09-30" and E.cq("2026-01-31") == "2025-12-31" and E.cq("2026-12-31") == "2026-12-31"
    assert E.season("2026-11-20") == "2026-09-30" and E.season("2027-01-10") == "2026-09-30" and E.season("2027-01-15") == "2026-12-31"


def test_beat_two_sources():
    assert E.beat(3.69, 3.31) == "hi" and E.beat(0.46, 0.52) == "lo" and E.beat(1.34, 1.33) == "ok" and E.beat(0.10, 0.105) == "ok"
    raw = {"q": {"2026-09-30": {"rt": "2026-10-29T07:00", "ea": 3.69, "ee": 3.31, "rev": 1042.6, "ni": 216.8}},
           "ts": {"2026-09-30": {"rev": 1042.6, "ni": 216.8}, "2025-09-30": {"rev": 996.3, "ni": 145.8}},
           "snap": {"2026-09-30": {"r": 1000.0, "d": "2026-10-28"}},
           "ev": {"2026-09-30": [["2026-10-27", 102], ["2026-10-28", 119.69], ["2026-10-29", 150.52], ["2026-10-30", 151]]},
           "p1m": [["2026-11-19", 157.31], ["2026-10-21", 110.0]]}
    r = E.company("CROX", raw, {"2026-10-29": {"CROX": [3.69, 3.30, 9, "Sep/2026"]}}, "2026-09-30", "2026-11-19T20:00")
    assert r["in"] and r["eps"]["k"] == "hi" and r["eps"]["src"] == "both"
    assert r["revb"] == {"k": "hi", "p": 4.3, "est": 1000.0, "d": "2026-10-28"}
    assert r["rev_yoy"] == 4.6 and r["ni_yoy"] == 48.7 and E.growth(r) == "up"
    assert r["react"] == {"f": "2026-10-28", "t": "2026-10-29", "p": 25.8, "k": "pre"}          # 盤前：前一天收盤 → 當天收盤
    assert r["px1m"] == 43.0
    r2 = E.company("CROX", raw, {"2026-10-29": {"CROX": [3.30, 3.31, 9, "Sep/2026"]}}, "2026-09-30", "2026-11-19T20:00")
    assert r2["eps"]["k"] == "mix" and r2["eps"]["n"][:2] == [3.30, 3.31]                      # 兩家不一致：寫兩邊
    r3 = E.company("CROX", dict(raw, snap={}), {}, "2026-09-30", "2026-11-19T20:00")
    assert r3["eps"]["src"] == "yahoo" and r3["revb"] == {"k": "nosnap"}
    r4 = E.company("CROX", raw, {}, "2026-12-31", "2026-11-19T20:00")
    assert r4["in"] is False and r4["last"][0] == "2026-09-30"


def test_react_after_close_and_loss_text():
    ev = [["2026-11-18", 140.0], ["2026-11-19", 145.98], ["2026-11-20", 150.0]]
    assert E.react(ev, "2026-11-19T16:20") == {"f": "2026-11-19", "t": "2026-11-20", "p": 2.8, "k": "post"}
    assert E.react(ev, "2026-11-19T12:00")["f"] == "2026-11-18"
    assert E.react(ev[:2], "2026-11-19T16:20") is None                                        # 隔天還沒收盤
    assert E.ni_yoy(5, -1) == (None, "轉盈") and E.ni_yoy(-1, 5) == (None, "轉虧") and E.ni_yoy(-1, -2) == (None, "虧損")


def test_members_exclude_etfs_and_merge_share_classes(tmp_path):
    import shutil
    (tmp_path / "config").mkdir()
    (tmp_path / "data" / "funds").mkdir(parents=True)
    prof = {"profiles": {
        "ALPHABET A": {"country": "美國", "ticker": "GOOGL", "intro": "美國 Alphabet，搜尋"},
        "ALPHABET C": {"country": "美國", "ticker": "GOOG", "intro": "美國 Alphabet，搜尋"},
        "iShares ACWI ETF": {"country": "美國", "ticker": "ACWI", "intro": "iShares MSCI ACWI ETF（ACWI），追蹤"},
        "BLACKROCK": {"country": "美國", "ticker": "BLK", "intro": "美國貝萊德（BlackRock），資產管理；旗下 iShares ETF"},
        "台積電": {"country": "台灣", "ticker": "2330", "intro": "台灣台積電，晶圓代工"}}}
    (tmp_path / "config" / "holding_profiles.json").write_text(json.dumps(prof, ensure_ascii=False))
    f = {"short_name": "某基金", "top_holdings": [{"name": n, "weight": 3.0} for n in prof["profiles"]]}
    (tmp_path / "data" / "funds" / "x.json").write_text(json.dumps(f, ensure_ascii=False))
    (tmp_path / "data" / "etf_holdings.json").write_text(json.dumps({"etfs": {}}))
    M = E.members(tmp_path)
    assert "GOOG" not in M and "ACWI" not in M and "BLK" in M and "2330" not in M
    assert M["GOOGL"]["who"][0] == ["某基金", 6.0]                                           # 兩種股別比重相加
    shutil.rmtree(tmp_path / "config")


def test_summary_counts():
    rows = {"A": {"in": True, "eps": {"k": "hi"}, "revb": {"k": "nosnap"}, "ni_yoy": 20.0, "react": {"p": 3.0}},
            "B": {"in": True, "eps": {"k": "mix"}, "revb": {"k": "lo"}, "ni_txt": "轉虧", "react": {"p": -5.0}},
            "C": {"in": False, "ed": ["2026-11-25"], "ede": False}, "D": {"in": False, "ed": ["2027-02-01"]}}
    s = E.summary(rows, "2026-11-20")
    assert s["in"] == 2 and s["eps"]["hi"] == 1 and s["eps"]["mix"] == 1 and s["rev"]["lo"] == 1 and s["rev"]["nosnap"] == 1
    assert s["g"] == {"up": 1, "flat": 0, "dn": 1, "na": 0} and s["rx"] == {"up": 1, "dn": 1, "n": 2, "med": -1.0}
    assert s["upcoming"] == [["2026-11-25", "C", False]]
    assert S.VER == 6


def _usdoc():
    raw = {"q": {"2026-09-30": {"rt": "2026-10-29T07:00", "ea": 3.69, "ee": 3.31, "rev": 1042583000, "ni": 216755000},
                 "2025-09-30": {"rev": 996301000, "ni": 145816000}},
           "ev": {"2026-09-30": [["2026-10-28", 119.69], ["2026-10-29", 150.52]]}, "p1m": [["2026-11-19", 157.31], ["2026-10-21", 118.0]]}
    rows = {"CROX": E.company("CROX", raw, {"2026-10-29": {"CROX": [3.30, 3.31, 9, "Sep/2026"]}}, "2026-09-30", "2026-11-19T20:00"),
            "WMT": {"q": "2026-09-30", "in": False, "ed": ["2026-11-25"], "ede": False, "last": ["2026-07-31", "2026-08-20T07:00"]}}
    rows["CROX"].update({"n": "卡駱馳", "ind": "休閒鞋品牌商", "who": [["美股強勢品質股", None]]})
    rows["WMT"].update({"n": "沃爾瑪", "ind": "零售", "who": [["某基金", 2.0], ["00409A", 1.0]]})
    return {"q": "2026-09-30", "made": "2026-11-20", "at": "2026-11-19", "rows": rows, "sum": E.summary(rows, "2026-11-20")}


def test_page_us_pane_and_switch():
    from arm.lab import earnpage as P
    tw = {"q": "2026-09-30", "made": "2026-11-20", "rows": {"2881": {"n": "富邦金", "q": "2026-09-30", "in": False, "who": [["復華", 3.0]]}},
          "sum": {"n": 1, "in": 0, "out": ["2881"], "eps": {"up": 0, "flat": 0, "dn": 0, "na": 0}, "fy": {"lo": 0, "ok": 0, "hi": 0, "na": 0},
                  "decel": 0, "stale": 0, "suspect": [], "med_rev": None}}
    h = P.block(tw, _usdoc())
    assert h.count('id="ern-root"') == 1 and 'class="ern-mkt"' in h and '<div class="ern-pane" data-m="us" hidden>' in h
    assert "財報季・2026 第三季（美股）" in h and "美股 11/19 收盤的資料" in h and "已公布 1 家、還沒公布 1 家" in h
    assert "接下來兩週：沃爾瑪 11/25" in h and "EPS 兩家不一致</span>" in h and "那斯達克實際 <b>3.30</b>" in h
    assert "10/29（四）盤前公布" in h and "財報後股價（10/28 收盤 → 10/29 收盤）" in h and "+26%" in h
    assert "沒有公布前的營收預估紀錄" in h and "第三季還沒公布；下次財報 11/25（三）" in h and "上一次公布是 8/20" in h
    for i in ("ern-grp", "ern-q", "ern-n", "ern-fs"):                     # 兩個市場的控制項 id 不重複
        assert h.count(f'id="{i}"') == 1 and h.count(f'id="{i}-us"') == 1
    for w in ("保證", "必漲", "必跌", "建議買", "建議賣", "目標價", "會漲", "會跌"):
        assert w not in h
    only = P.block(tw)                                                    # 沒有美股：只有台股、沒有切換
    assert 'class="ern-mkt"' not in only and 'data-m="tw"' in only
    assert "querySelectorAll('.ern-pane')" in P.JS and "ernMk" in P.JS


def test_new_listing_has_no_empty_quarters_in_front():
    X = "Revenues"
    raw = {"q": {"2026-06-30": {"rt": "2026-08-01T16:05", "rev": 12}, "2026-09-30": {"rt": "2026-11-01T16:05", "rev": 15}},
           "sec": {"rev": {X: {"2025-09-30": 9, "2025-12-31": 9, "2026-06-30": 12, "2026-09-30": 15}}, "ni": {}, "ly": {X: {"2026-06-30": 8, "2026-09-30": 9}}}}
    r = E.company("NEW", raw, {}, "2026-09-30", "2026-11-19T20:00")
    assert r["rev8"] == [["2026-06-30", 50.0], ["2026-09-30", 66.7]]


def _raw_levels():
    q = ["2025-03-31", "2025-06-30", "2025-09-30", "2025-12-31", "2026-03-31", "2026-06-30", "2026-09-30"]
    rev = dict(zip(q, [273e8, 264e8, 280e8, None, 302e8, 315e8, 299e8]))
    sec = {"rev": {"Revenues": {k: v for k, v in rev.items() if v}}, "ni": {k: v for k, v in zip(q, [74e8, 71e8, 85e8, None, 86e8, 91e8, 69e8]) if v},
           "ly": {"Revenues": {"2026-03-31": 282e8, "2026-06-30": 274e8, "2026-09-30": 290e8}, "ni": {"2026-03-31": 73e8, "2026-06-30": 72e8, "2026-09-30": 83e8}}}
    return {"sec": sec, "q": {"2025-12-31": {"rt": "2026-01-14T06:45", "ea": 1, "rev": 283e8}, "2026-06-30": {"rt": "2026-07-14T06:45", "ea": 1, "rev": 315e8},
                              "2026-09-30": {"rt": "2026-10-14T06:45", "ea": 1, "rev": 299e8}},
            "ts": {"2025-09-30": {"op": 290e8, "ni": 83e8}, "2025-12-31": {"op": 311e8, "ni": 75e8}, "2026-09-30": {"op": 299e8, "ni": 69e8}}}


def test_card_quarters_keep_one_basis():
    """個股卡的近 12 季：全年重編過的第四季（BAC 2025）不用舊口徑的來源補（311），用重疊季都一樣的來源（283）；淨利標「重編」給個股卡重算。"""
    raw = _raw_levels()
    rows = {r[0]: r for r in E.card_q(raw, "2026-09-30", E.rev_sources(raw))}
    assert rows["2025-12-31"][1] == 283e8 and rows["2025-12-31"][2] is None and rows["2025-12-31"][3] is None and rows["2025-12-31"][6] == 1
    assert rows["2026-09-30"][1] == 299e8 and rows["2026-09-30"][4] == 83e8 and rows["2026-09-30"][6] == 0
    assert rows["2025-12-31"][5] == "2026-01-14"
    # 兩個來源差一倍的（LADR）：別的來源不拿來補
    raw = {"q": {"2026-06-30": {"rt": "2026-07-23T07:00", "ea": 1, "rev": 58e6}, "2026-09-30": {"rt": "2026-10-16T07:00", "ea": 1, "rev": 60e6}},
           "ts": {"2025-09-30": {"rev": 57e6}, "2026-09-30": {"rev": 112e6}}}
    got = dict(E.levels(raw, "2026-09-30", "rev"))
    assert got["2026-09-30"] == 112e6 and got["2026-06-30"] is None


def test_currency_of_companies_not_in_dollars(tmp_path):
    (tmp_path / "data" / "lab").mkdir(parents=True)
    (tmp_path / "data" / "lab" / "ussx_card_held.json").write_text(json.dumps({"s": {"SPOT": {"an": {"cur": "EUR"}}, "NVDA": {"an": {"cur": "USD"}}, "X": {}}}), encoding="utf-8")
    assert E.currencies(tmp_path) == {"SPOT": "EUR"}
    from arm.lab import earnpage as EP
    assert EP._usd(4969e6, "EUR") == "49.7 億歐元" and EP._usd(4969e6) == "49.7 億美元"


def test_card_net_income_prefers_reported_over_adjusted():
    """證監會那邊沒有淨利的公司（AVAV）：Yahoo 財報口徑優先，分析師口徑（調整後）只補財報口徑沒有的那一季。"""
    raw = {"q": {"2026-04-30": {"rt": "2026-06-24T16:05", "ea": 1, "ni": 63e6}, "2026-10-31": {"rt": "2026-12-08T16:05", "ea": 1, "ni": 12.8e6}},
           "ts": {"2026-01-31": {"ni": -243.8e6}, "2026-04-30": {"ni": -24.1e6}}}
    assert [v for _, v in E.levels(raw, "2026-10-31", "ni")] == [-243.8e6, -24.1e6, 12.8e6]
