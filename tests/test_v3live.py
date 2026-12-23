"""月營收驚喜／財報驚喜每天的名單（arm/lab/v3live.py）：名單以第一次到齊那天為準（2026-12-23）。

11、12 月兩期的月營收晚一兩天才進來，頁面卻從期限隔天的開盤算成績；第 3 季財報少 121 家，補齊之後正在抱的 5 檔會被換掉。
這裡守：沒到齊不出名單、出過的名單不再變、買進日＝看得到名單之後的第一個開盤、停牌的上櫃公司不會從股票池消失。"""
import json
from datetime import date, timedelta
from pathlib import Path

from arm.lab import analyze, bt3d, store, v3live

CAL = [d.isoformat() for i in range(60) if (d := date(2026, 11, 2) + timedelta(days=i)).weekday() < 5]
SC = {f"{1000 + i}": float(30 - i) for i in range(25)}


def test_seen_is_the_last_day_whose_next_open_can_be_bought():
    i = lambda at: CAL[v3live._seen(CAL, at)]
    assert i("2026-11-10 21:47") == "2026-11-10" and i("2026-11-11 05:08") == "2026-11-10"      # 趕得上 11/11 開盤
    assert i("2026-11-12 06:52") == "2026-11-11" and i("2026-11-11 15:40") == "2026-11-11"      # → 11/12 開盤
    assert i("2026-11-14 08:55") == "2026-11-13"                                                 # 週六 → 週一開盤


def test_list_is_fixed_the_first_time_it_is_complete(monkeypatch):
    full = {"2026-10": True, "2026-11": False}
    monkeypatch.setattr("arm.lab.collect.rev_full", lambda ym: full[ym])
    t1, t2 = CAL.index("2026-11-10"), CAL.index("2026-12-10")
    key, L = {t1: "2026-10", t2: "2026-11"}, {}
    cal = CAL[:t2 + 1]
    got, wait, new = v3live.settle("v7m", "p7", [(t1, None, SC)], CAL[:t1 + 2], key, {}, L, "2026-11-12 06:52")
    assert new and wait is None and got[0][0] == t1 + 1 and got[0][3] == t1                     # 晚一天看到 → 晚一天買
    assert [c for c, _ in L["v7m"]["2026-11-10"]["p"]] == ["1000", "1001", "1002", "1003", "1004"]
    # 11 月營收還沒到齊：不出新名單、上一期照抱；晚報的公司進來也不換掉已經在抱的
    late = {**SC, "9999": 99.0}
    got, wait, new = v3live.settle("v7m", "p7", [(t1, t2, late), (t2, None, SC)], cal, key, {}, L, "2026-12-10 21:47")
    assert not new and wait == {"d": "2026-12-10", "why": "11 月營收"} and len(got) == 1 and got[0][1] is None
    assert "9999" not in dict(got[0][4]["p"])
    full["2026-11"] = True
    got, wait, new = v3live.settle("v7m", "p7", [(t1, t2, late), (t2, None, SC)], CAL[:t2 + 3], key, {}, L, "2026-12-12 08:55")
    assert new and wait is None and got[0][1] == got[1][0] == t2 + 1                             # 上一期抱到新名單看得到那天才換


def test_list_waits_for_the_close_when_first_seen_during_the_day(monkeypatch):
    """12/11 10:15 第一次到齊：不能寫「12/11 開盤買進」，收盤後又改成 12/14（獨立審查 2026-12-23）。"""
    monkeypatch.setattr("arm.lab.collect.rev_full", lambda ym: True)
    t, L = CAL.index("2026-12-10"), {}
    a = lambda cal, at: v3live.settle("v7m", "p7", [(t, None, SC)], cal, {t: "2026-11"}, {}, L, at)       # noqa: E731
    got, wait, new = a(CAL[:t + 1], "2026-12-11 10:15")
    assert not got and not new and wait == {"d": "2026-12-10", "why": "今天收盤的資料"} and not L["v7m"]
    got, wait, new = a(CAL[:t + 2], "2026-12-11 15:40")
    assert new and got[0][0] == t + 1                                                                     # 12/14 開盤買
    L.clear()
    got, wait, new = a(CAL[:t + 1], "2026-12-11 06:52")                                                    # 開盤前看到＝當天買
    assert new and got[0][0] == t


def test_quarter_is_complete_only_with_enough_companies():
    eps = {str(c): {"2026-06-30": 1.0, **({"2026-09-30": 1.0} if c < 93 else {})} for c in range(100)}
    assert v3live._lacking("p3", "2026-09-30", eps) == "第 3 季財報"
    eps["95"]["2026-09-30"] = eps["96"]["2026-09-30"] = 1.0
    assert v3live._lacking("p3", "2026-09-30", eps) is None


def test_past_lists_are_what_the_page_showed():
    """2026-12-23 補進去的 6 份＝當時網頁上的名單與時間（git 上的 x9.html）；這個檔只增不改。"""
    L = json.loads((Path(store.LAB) / v3live.LISTS).read_text(encoding="utf-8"))
    assert L["v7m"]["2026-12-10"]["at"] == "2026-12-12 08:55" and L["v7m"]["2026-11-10"]["at"] == "2026-11-12 06:52"
    assert [c for c, _ in L["v3l"]["2026-11-16"]["p"]] == ["2412", "6213", "3044", "3167", "6672"]
    assert [c for c, _ in L["v7m"]["2026-12-10"]["p"]] == ["7751", "5309", "6739", "6690", "6870"]
    assert all(len(r["p"]) == v3live.N and r["at"][:10] >= d for v in L.values() for d, r in v.items())


def test_late_filers_come_from_the_refetched_table(monkeypatch):
    docs = {"v3isq": [("2026Q1", {"sii": {"1": 1.0, "2": 2.0}}), ("2026Q2", {"sii": {"1": 3.0}})],
            "fsq": [("2026Q2", {"is_sii": {"1": {"eps": 9.0}, "2": {"eps": 5.0}, "3": {"eps": None}}})]}
    monkeypatch.setattr(store, "load", lambda k: docs[k])
    assert bt3d.mops_quarterly() == {"1": {"2026-03-31": 1.0, "2026-06-30": 2.0}, "2": {"2026-03-31": 2.0, "2026-06-30": 3.0}}


def test_halted_otc_stock_stays_in_the_pool(monkeypatch):
    from arm.lab import packtest as PT
    monkeypatch.setattr(PT, "issued_now", lambda *a, **k: {})
    D = object.__new__(analyze.Data)
    q = lambda n: [1, 1, 1, 1, 1, 1, n]
    D.cal = CAL[:3]
    D.mkt = {CAL[0]: {"q_tp": {"6870": q(100), "5309": q(7)}}, CAL[1]: {"q_tp": {"5309": q(8)}}, CAL[2]: {"q_tp": {"5309": q(9)}}}
    assert D.issued() == {"5309": 9, "6870": 100}
