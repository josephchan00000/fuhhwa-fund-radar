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


def test_cut_ratio_by_the_official_reason():
    """彌補虧損＝參考價 ÷ 停牌前收盤；退還股款要把退回的錢扣掉；月底股數比（整數股）只差參考價進位就用它；股價在 10 元附近、或那年的現金股利
    也在同一天發的，只能用股數比。"""
    assert E.cut_ratio(9.92, 19.09, "彌補虧損", 1000 / 700) == 19.09 / 9.92                      # 同時有現金增資：股數比不準，照參考價
    assert abs(E.cut_ratio(81.3, 105.06, "退還股款") - 4 / 3) < 0.002                            # 瑞儀：退還現金 25%
    assert abs(E.cut_ratio(81.3, 105.06, "現金減資", 1.42) - 4 / 3) < 0.002                      # 股數比差太多（別的增減資混在一起）：不用
    assert E.cut_ratio(11.7, 11.88, "退還股款", 10 / 9) == 10 / 9 and E.cut_ratio(10.0, 10.0, "退還股款", 1.25) == 1.25   # 中電 2020：參考價進位差很多
    assert E.cut_ratio(20.0, 19.5, "退還股款", 1.25) == 1.25 == E.cut_ratio(20.0, 22.0, "退還股款", 1.25, paid=False)      # 同一天還發股利
    assert E.cut_ratio(10.0, 10.0, "退還股款") is None                                                      # 解不出來、月底股數還沒有
    assert E._cut_shares({"2020-08": (1, 200), "2020-09": (1, 200), "2020-11": (1, 150)}, "2020-11-02") == 200 / 150 and E._cut_shares({}, "2020-11-02") is None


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


def test_company_that_does_not_restate_a_reduction_keeps_net_income_over_shares():
    """沒追溯、只加權的減資（那一季的累計股數只跳一部分）：之後同一年的累計都是加權 → 單季淨利 ÷ 事件前的股數換成現在的。"""
    c = _cum([(2025, 4, 8.0, 800, 52.0, 5200), (2026, 1, 2.0, 200, 54.0, 5400), (2026, 2, 5.0, 440, 70.0, 5250), (2026, 3, 8.4, 700, 72.0, 5400)])
    r = E.convert(c, [("2026-05-20", 4 / 3, "cut")])                                    # 帳上 5250 ÷ 70 ＝ 75 股：第二季就換了
    assert [round(r["eps"][q], 2) for q in ("2026-03-31", "2026-06-30", "2026-09-30")] == [2.67, 3.2, 3.47]
    assert r["bv"]["2026-03-31"] == 72.0 and r["bv"]["2026-06-30"] == 70.0


def test_rights_issue_rows_are_not_stock_dividends():
    """證交所的表上，配股和現金增資都寫「權」：看除權明細。啟碁 2023-11、台船 2023-12 是現金增資；牧德 2025-11 是配股。"""
    from arm.lab import packtest as PT
    ev, sh = E.events(), PT.share_events()
    assert [k for d, _, k in sh["6285"] if d == "2023-11-08"] == [1.0] and not [x for x in ev.get("6285", []) if x[0] == "2023-11-08"]
    assert not [x for x in ev.get("2208", []) if x[0].startswith("2023-12")]
    assert [round(k, 4) for d, k, _ in ev["3563"] if d == "2025-11-04"] == [0.9091]
    kinds = [x for v in ev.values() for x in v]
    assert len(kinds) > 2500 and all(0 < k < 60 and (k > 1 or kind != "cut") and (k < 1 or kind != "stk") for _, k, kind in kinds)
    assert not [(c, d) for c, v in sh.items() if len(c) == 4 for d, _, k in v if k is None and d < "2026-12"]     # 普通股 2013 年起的明細一筆不缺（特別股沒抓）


def test_reductions_mixed_with_other_changes():
    """中和 1417：2019-09 彌補虧損、2020-02 退還股款——後一件不能認到前一件跳的那一格；一詮 1460：第二季財報就追溯了（每股盈餘太小，看不出跳動）。"""
    T = E.table()
    assert abs(T["1417"]["bv"]["2019-06-30"] - 19.12) < 0.01 and abs(T["1417"]["fy"]["2019"] - 317339 / 191.4e3) < 0.03
    assert T["1460"]["fy"]["2021"] == 0.39 and T["1460"]["bv"]["2021-06-30"] == 9.94
    for c, y, v in (("6465", "2021", -1.885), ("3557", "2016", -2.16), ("3629", "2015", -11.51)):          # 減資和現金增資同一季：帳上看不出跳動，比平均股數
        assert abs(T[c]["fy"][y] - v) < 0.01, (c, T[c]["fy"][y])


def test_reviewed_companies():
    """2026-12-23 第十二輪逐家用「單季淨利 ÷ 股數」手算過的。"""
    T = E.table()
    for c, q, v in (("9941", "2026-09-30", 2.01), ("5871", "2026-09-30", 2.89), ("2348", "2026-09-30", 2.21), ("2883", "2025-09-30", 0.80),
                    ("8422", "2025-09-30", 0.25), ("2327", "2025-09-30", 3.09), ("5283", "2025-09-30", 1.90), ("6108", "2026-09-30", 2.51)):
        assert abs(T[c]["eps"][q] - v) < 0.011, (c, q, T[c]["eps"][q])


def test_converted_eps_matches_net_income_over_shares():
    """整個市場對一次：2024 年起單季每股盈餘 ≈ 單季淨利 ÷（權益 ÷ 每股淨值，換成現在的股數）；對不上的多半是中間有現金增資。"""
    T, ev, ni, sh = E.table(), E.events(), {}, {}
    for key, doc in store.load("fsq"):
        y, q = int(key[:4]), int(key[5])
        for m in ("sii", "otc") if y >= 2024 else ():
            for c, d in (doc.get(f"is_{m}") or {}).items():
                ni[c, y, q] = d.get("nip")
            for c, b in (doc.get(f"bs_{m}") or {}).items():
                now = (T.get(c) or {"bv": {}})["bv"].get(f"{y}-{E.QEND[q]}")
                if now and b.get("eqp"):
                    sh[c, y, q] = b["eqp"] / now
    r = []
    for (c, y, q), n in sh.items():
        a, b, e = ni.get((c, y, q)), ni.get((c, y, q - 1)) if q > 1 else 0, T[c]["eps"].get(f"{y}-{E.QEND[q]}")
        if a is not None and b is not None and e is not None and abs(e) >= 0.3 and any(d >= "2025" for d, _, _ in ev[c]):
            r.append(abs(e * n / (a - b) - 1) < 0.08)
    assert len(r) > 1500 and sum(r) / len(r) > 0.88, (sum(r), len(r))


def test_each_report_is_compared_with_the_share_count_not_only_with_the_jump():
    """2026-12-23 第十二輪審查：同一季有現金增資（鑫永洋）、每股盈餘太小看不出跳動（智基）、到年報才換（祺驊、龍德造船）、除權前三個月的那一份就換了（信立、康霈）。"""
    T = E.table()
    for c, want in (("6241", {"2026-06-30": -0.25, "2026-09-30": 0.36}), ("6294", {"2025-06-30": 2.16, "2025-09-30": 0.45}),
                    ("1593", {"2023-09-30": 0.20, "2023-12-31": 0.27}), ("6753", {"2024-09-30": 0.79, "2024-12-31": 1.29}),
                    ("6919", {"2025-03-31": -0.11, "2025-06-30": -0.17}), ("4303", {"2025-03-31": 5.39, "2025-06-30": -4.25, "2025-09-30": 6.13}),
                    ("4806", {"2026-06-30": -0.08}), ("3073", {"2025-03-31": 0.71})):
        for q, v in want.items():
            assert abs(T[c]["eps"][q] - v) < 0.011, (c, q, T[c]["eps"][q])
    assert T["6241"]["bv"]["2026-09-30"] == 12.15 and abs(T["6241"]["bv"]["2026-06-30"] - 7.57 * 1.3704) < 0.01        # 新股恢復買賣以前就登記完：9/30 一定是新股數


def test_by_level_refuses_when_it_cannot_tell():
    g, W = -0.0953, [1000.0] * 12                                                        # 配股一成，股數都換成現在的
    old, new = 1000 / 1.1, 1000.0
    S = [old] * 6 + [new] * 6
    err = [0.001] * 12
    assert E.by_level(S, err, W, [0.0] * 12, g, [4, 5, 6, 7], 7) == 6
    assert E.by_level([old, new * 1.04] * 3 + [new, old] * 3, err, W, [0.0] * 12, g, [4, 5, 6, 7], 7) is None             # 這一家平常就跳來跳去
    assert E.by_level(S, [0.001] * 5 + [0.2] * 2 + [0.001] * 5, W, [0.0] * 12, g, [4, 5, 6, 7], 6) == 6                    # 第 5、6 份看不出來 → 5～7 都說得通，照另一個算法
    assert E.by_level(S, err, W, [0.0] * 4 + [0.3] * 4 + [0.0] * 4, g, [4, 5, 6, 7], 6) is None                            # 那幾季股數一直在增加（現金增資）


def test_a_refund_near_ten_dollars_waits_for_the_month_end_share_count(monkeypatch):
    """每股退 10 元、股價也在 10 元附近：參考價看不出減了幾成。月底股數出來以前先不算這一件，不能當成倍數 1（後面要除以 log 倍數，會整個當掉）。"""
    from arm.lab import company, store
    monkeypatch.setattr(store, "_MEMO", {})
    monkeypatch.setattr(store, "read_json", lambda f, d=None: {"rows": [["2026-12-21", "1234", 10.0, 10.0, 0, "退還股款"]]} if f == "unitchg.json" else d)
    mp = {"1234": {"2026-10": (10.0, 100), "2026-11": (10.0, 100)}}
    monkeypatch.setattr(company, "month_px", lambda: mp)
    assert "1234" not in E.events()
    monkeypatch.setattr(store, "_MEMO", {})
    mp["1234"]["2026-12"] = (10.0, 80)
    assert E.events()["1234"] == [("2026-12-21", 1.25, "cut")]


def test_a_merger_in_the_same_year_as_a_reduction_adds_its_shares():
    """減資那年的當年累計是加權平均、不能直接相減，要用股數除；同一年又合併（敦泰 2015、同欣電 2020），股數要跟著帳上變多。
    和成 1810：股價 10 元附近的退還股款、股數表七個月後才換，也要換到。"""
    T = E.table()
    for c, q, x in (("3545", "2015-09-30", 0.97), ("3545", "2015-12-31", 0.14), ("6271", "2020-09-30", 1.86), ("6271", "2020-12-31", 2.35)):
        assert abs(T[c]["eps"][q] / x - 1) < 0.1, (c, q, T[c]["eps"][q])
    assert abs(E.events()["1810"][0][1] - 1.2195) < 0.001 and abs(T["1810"]["eps"]["2022-03-31"] - 0.26 * 1.2195) < 0.001
