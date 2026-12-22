"""每股盈餘換成現在的股數（arm/lab/epsunit.py；wiki/lab/company.md「每股數字的股數單位」）。"""
import statistics as st

from arm.lab import company, epsunit as E, store


def _cum(rows):
    """[(年, 季, 累計 EPS, 累計淨利, 每股淨值, 權益)]"""
    return {(y, q): {"eps": e, "n": n, "bv": b, "eq": q0} for y, q, e, n, b, q0 in rows}


BASE = [(2025, 3, 6.0, 600, 50.0, 5000), (2025, 4, 8.0, 800, 52.0, 5200), (2026, 1, 2.0, 200, 54.0, 5400)]


def test_split_between_reports_does_not_make_a_loss():
    """面額 10 元改 1 元：前三季累計變成新股數，舊的算法 −4.14＋… 直接相減會變成虧損。"""
    c = _cum(BASE + [(2026, 2, 4.4, 440, 56.0, 5600), (2026, 3, 0.7, 700, 6.0, 6000)])
    r = E.convert(c, [("2026-09-01", 0.1, "par")])
    assert r["eps"]["2026-09-30"] == 0.26 and r["eps"]["2026-06-30"] == 0.24 and r["fy"]["2025"] == 0.8
    assert r["bv"] == {"2025-09-30": 5.0, "2025-12-31": 5.2, "2026-03-31": 5.4, "2026-06-30": 5.6, "2026-09-30": 6.0}


def test_report_sent_before_the_ex_date_is_still_in_old_shares():
    """8/5 除權、期限 8/14：多半在除權前就送出去了 → 看「淨利 ÷ 每股盈餘」在哪一份跳，不只看日期。"""
    old = E.convert(_cum(BASE + [(2026, 2, 4.4, 440, 56.0, 5600), (2026, 3, 6.0, 720, 50.0, 6000)]), [("2026-08-05", 1 / 1.2, "stk")])
    assert abs(old["eps"]["2026-06-30"] - 2.0) < 0.01 and abs(old["eps"]["2026-09-30"] - (6.0 - 4.4 / 1.2)) < 0.01
    new = E.convert(_cum(BASE + [(2026, 2, 3.6667, 440, 56.0, 5600), (2026, 3, 6.0, 720, 50.0, 6000)]), [("2026-08-05", 1 / 1.2, "stk")])
    assert abs(new["eps"]["2026-06-30"] - 2.0) < 0.01 and abs(new["eps"]["2026-09-30"] - old["eps"]["2026-09-30"]) < 0.01


def test_cash_reduction_is_weighted_not_restated():
    """退還現金的減資：當年累計是加權平均的股數，相減不準 → 單季淨利 ÷ 季底股數。"""
    c = _cum(BASE + [(2026, 2, 4.4, 440, 56.0, 5600), (2026, 3, 7.4, 700, 80.0, 6000)])        # 股數 100 → 75
    r = E.convert(c, [("2026-09-01", 4 / 3, "cut")])
    assert abs(r["eps"]["2026-09-30"] - 260 / 75) < 0.01 and abs(r["eps"]["2026-06-30"] - 240 / 75) < 0.01


def test_cut_ratio_uses_share_counts_to_tell_cash_from_loss():
    assert abs(E.cut_ratio(81.3, 105.06, (400, 300)) - 4 / 3) < 0.002                            # 瑞儀：退還現金 25%
    assert abs(E.cut_ratio(9.92, 19.09, (1000, 520)) - 19.09 / 9.92) < 1e-9 and E.cut_ratio(10, 20, None) == 2.0


def test_real_companies_match_an_independent_source():
    """真的落檔：緯穎、寶雅第三季不再是虧損；FinMind 自己公布的單季（各季單獨公布、不是相減）和換出來的一致。"""
    T = E.table()
    assert 40 < T["6669"]["eps"]["2026-09-30"] < 43 and 0.9 < T["5904"]["eps"]["2026-09-30"] < 1.0
    from arm.lab import bt3d
    raw, a, b = bt3d.mops_quarterly(), [], []
    for c in store.dates("fin"):
        for q, v in ((store.read("fin", c) or {}).get("eps") or {}).items():
            x, y = raw.get(c, {}).get(q), T.get(c, {}).get("eps", {}).get(q)
            if x is not None and y is not None and abs(x - v) >= max(0.05, 0.02 * abs(v)):       # 相減和單獨公布的對不上的季
                a.append(abs(x - v) / max(abs(v), 0.2))
                b.append(abs(y - v * T[c]["k"][q]) / max(abs(v * T[c]["k"][q]), 0.2))
    assert len(b) > 80 and st.median(b) < 0.01 < 0.04 < st.median(a)


def test_company_file_keeps_reported_numbers_and_adds_converted_ones():
    u = company.unit_doc(E.events()["5904"], E.table()["5904"])
    assert u["e"]["2026-06-30"] == 0.81 or u["e"]["2026-06-30"] == 0.82
    assert any(k == 0.1 for _, k in u["k"]) and company.unit_doc(E.events().get("2330"), None) is None
    raw, now = company.quarters({"2026-06-30": {"eps": 8.15}}, {}), company.quarters({"2026-06-30": {"eps": 8.15}}, {}, E.table()["5904"])
    assert raw["2026-06-30"]["eps"] == 8.15 and abs(now["2026-06-30"]["eps"] - 0.815) < 1e-6
    ev = E.events()["5904"]
    assert abs(E.upto(ev, "2026-07-01") - 0.1) < 1e-9 and E.upto(ev, "2026-08-11") == 1 == E.upto(None, "2020-01-01")
