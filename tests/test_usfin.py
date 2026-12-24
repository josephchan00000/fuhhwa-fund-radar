"""美股個股卡的季報摘要（arm/lab/usfin.py；docs/lab_review_plan.md 第 4 節 (b)(c)）：單季（第四季＝全年 − 前三季）、
營收取最早公布的項目、毛利沒有就用營收減成本、時點項目（股東權益）和季底差幾天也對得上、流通股數、這一批的代號、沒變不寫。"""
import json

import pytest

from arm.lab import usfin as UF


def _doc():
    rev = [["2024-01-01", "2024-03-31", 100e6, "2024-05-01", "10-Q"], ["2024-01-01", "2024-06-30", 210e6, "2024-08-01", "10-Q"],
           ["2024-04-01", "2024-06-30", 110e6, "2024-08-01", "10-Q"], ["2024-01-01", "2024-09-30", 330e6, "2024-11-01", "10-Q"],
           ["2024-07-01", "2024-09-30", 120e6, "2024-11-01", "10-Q"], ["2024-01-01", "2024-12-31", 460e6, "2025-02-20", "10-K"],
           ["2025-01-01", "2025-03-31", 140e6, "2025-05-01", "10-Q"]]
    cost = [[s, e, v * 0.6, fd, fm] for s, e, v, fd, fm in rev]
    eps = [[s, e, v / 100e6, fd, fm] for s, e, v, fd, fm in rev]
    ni = [[s, e, v * 0.1, fd, fm] for s, e, v, fd, fm in rev]
    oi = [[s, e, v * 0.2, fd, fm] for s, e, v, fd, fm in rev]
    eq = [["", "2024-03-30", 500e6, "2024-05-01", "10-Q"], ["", "2024-06-29", 510e6, "2024-08-01", "10-Q"],
          ["", "2024-09-28", 520e6, "2024-11-01", "10-Q"], ["", "2024-12-31", 530e6, "2025-02-20", "10-K"],
          ["", "2025-03-29", 540e6, "2025-05-01", "10-Q"]]
    sh = [["", "2024-04-25", 50e6, "2024-05-01", "10-Q"], ["", "2025-04-25", 49e6, "2025-05-01", "10-Q"]]
    return {"cik": 1, "f": {"Revenues": rev, "CostOfRevenue": cost, "EarningsPerShareDiluted": eps, "NetIncomeLoss": ni,
                            "OperatingIncomeLoss": oi, "StockholdersEquity": eq, "EntityCommonStockSharesOutstanding": sh}}


def test_summary_quarters_q4_gross_profit_and_equity():
    x = UF.summary(_doc())
    q = {r[0]: r for r in x["q"]}
    assert [r[0] for r in x["q"]] == ["2024-03-31", "2024-06-30", "2024-09-30", "2024-12-31", "2025-03-31"]
    assert q["2024-12-31"][2] == 130.0 and q["2024-12-31"][1] == "2025-02-20"          # 第四季＝全年 460 − 前三季 330
    assert q["2024-12-31"][3] == 52.0                                                   # 毛利＝營收 − 成本（130 × 0.4）
    assert q["2024-12-31"][6] == 1.3 and q["2024-12-31"][4] == 26.0 and q["2024-12-31"][5] == 13.0
    assert q["2024-03-31"][7] == 500.0 and q["2025-03-31"][7] == 540.0                 # 股東權益：季底差幾天也對得上
    assert x["sh"] == [["2024-04-25", "2024-05-01", 50.0], ["2025-04-25", "2025-05-01", 49.0]]
    assert UF.summary({"f": {}}) is None and UF.summary(None) is None


def _eps(rows):
    """[(起日, 迄日, EPS, 公布日)] ＋同期間的營收（固定 100）、淨利（ni 欄）→ secfin 存檔。"""
    f = {"EarningsPerShareDiluted": [[a, b, v, fd, "10-Q"] for a, b, v, fd, _ in rows],
         "Revenues": [[a, b, 1e8, fd, "10-Q"] for a, b, _, fd, _ in rows], "NetIncomeLoss": [[a, b, n, fd, "10-Q"] for a, b, _, fd, n in rows]}
    return {"f": f}


Q24 = [("2024-01-01", "2024-03-31", 2.0, "2024-05-01", 1e8), ("2024-04-01", "2024-06-30", 2.0, "2024-08-01", 1e8),
       ("2024-07-01", "2024-09-30", 2.0, "2024-11-01", 1e8), ("2024-01-01", "2024-09-30", 6.0, "2024-11-01", 3e8)]


def test_eps_fourth_quarter_in_split_year():
    """分割那一年：前三季分割前、全年分割後，第四季要先換成同一種股數再減（ANET 2024 第四季曾經算成 −4.18）。"""
    doc = _eps([*Q24, ("2024-01-01", "2024-12-31", 2.0, "2025-02-20", 4e8)])                     # 12/4 一股變 4 股：全年 8 元 → 2 元
    q = UF.summary(doc, [["2024-12-04", 4.0]], "2025-03-01")
    assert [r[6] for r in q["q"]] == [0.5, 0.5, 0.5, 0.5] and q["sd"] == "2025-03-01"
    assert UF.summary(doc)["q"][-1][6] != 0.5
    assert UF.split_after([["2024-12-04", 1.046]], "2024-01-01") == 1.0                          # 分拆子公司的「倍數」不是分割
    assert UF.split_after([["2024-12-04", 0.2]], "2024-01-01") == 0.2 and UF.split_after([["2024-12-04", 4.0]], "2025-01-01") == 1.0


def test_eps_bad_scale_and_share_count_jump():
    """申報把 EPS 寫成一千倍（BE −100）改回來；上市那一年股數大變，減出來的第四季正負號都不對（CHYM）→ 用淨利 ÷ 前後一季的股數。"""
    rows = [(f"{y}-{a}", f"{y}-{b}", 0.2, f"{y}-12-01", 1e7) for y in ("2023", "2024") for a, b in
            (("01-01", "03-31"), ("04-01", "06-30"), ("07-01", "09-30"), ("10-01", "12-31"))]
    rows[5] = (*rows[5][:2], -200.0, *rows[5][3:4], -1e7)
    assert UF.summary(_eps(rows))["q"][5][6] == -0.2
    q = [["2025-09-30", "", None, None, None, -54.7, -0.15, None], ["2025-12-31", "", None, None, None, -44.8, 0.83, None],
         ["2026-03-31", "", None, None, None, 53.5, 0.13, None]]
    UF._q4_eps(q, {"2025-12-31"})
    assert -0.14 < q[1][6] < -0.10
    q[1][6] = 0.83
    UF._q4_eps(q, set())                                                                         # 公司自己有寫那一季的：不動
    assert q[1][6] == 0.83


def test_summary_lists_quarters_even_without_revenue():
    """換了營收項目的公司（ARR 的營收停在 2011 年）：有淨利、EPS 的季照列，不會把十幾年前那一季當成最近一季。"""
    doc = _eps(Q24[:3])
    doc["f"]["Revenues"] = [["2011-04-01", "2011-06-30", 5e6, "2011-08-01", "10-Q"]]
    q = UF.summary(doc)["q"]
    assert q[-1][0] == "2024-09-30" and q[-1][2] is None and q[-1][6] == 2.0
    assert UF.fresh(q, "2024-12-01") and not UF.fresh(q, "2025-06-01") and not UF.fresh([], "2025-06-01")


def test_codes_for_and_save_only_when_changed(tmp_path):
    L = {"now": {"hold": [{"c": "VLO"}], "buy": ["FTNT"], "list": [{"c": c} for c in ("VLO", "FTNT", "A", "B", "C", "D", "E", "F")]}}
    cs = UF.codes_for(L, held=[])
    assert cs[:2] == ["VLO", "FTNT"] and len(cs) == 8 and len(set(cs)) == 8
    p = tmp_path / "fin.json"
    doc = {"ver": UF.VER, "made": "2026-10-24", "sec": "2026-10-24", "codes": cs, "s": {"VLO": UF.summary(_doc())}}
    assert UF.save(doc, p) and UF.load(p)["s"]["VLO"]["q"][0][0] == "2024-03-31"
    assert not UF.save({**doc, "made": "2026-10-31"}, p)                                # 只有日期變＝不寫
    assert UF.save({**doc, "sec": "2026-10-31"}, p)
    p.write_text(json.dumps({"ver": 0}), encoding="utf-8")
    assert UF.load(p) == {}


def test_committed_file_matches_live_record():
    """入庫的季報涵蓋配置頁美股會出現的每一檔（每週六跟著每週紀錄更新）。"""
    from arm import fund_intro as FI
    from arm.lab import ussxqm as QM
    doc = UF.load()
    L = QM.load_live()
    if not doc or not L.get("now"):
        return
    want, _ = FI.qm_codes(L)
    assert set(want) <= set(doc["codes"])


# ── 同產業（GICS 細產業；docs/lab_review_plan.md 第 4 節 (e)） ─────────────────────────────────

def _wiki(rows, extra_table=True):
    """假的維基百科成分股頁：前面先放一張不相干的表、表頭照 S&P 500 頁的寫法（含註腳 sup）。"""
    t0 = "<table><tr><th>Date</th><th>Added</th></tr><tr><td>2020</td><td>X</td></tr></table>" if extra_table else ""
    hd = "<tr><th>Symbol</th><th>Security</th><th>GICS Sector</th><th>GICS Sub-Industry<sup>[1]</sup></th><th>HQ</th></tr>"
    body = "".join(f'<tr><td><a href="x">{s}</a></td><td>{n}</td><td>{sec}</td><td>{sub}</td><td>US</td></tr>' for s, n, sec, sub in rows)
    return f"<html>{t0}<table class=wikitable>{hd}{body}</table></html>"


def test_parse_wiki_symbol_cleanup_and_header_columns():
    g = UF.parse_wiki(_wiki([("BRK.B", "Berkshire Hathaway", "Financials", "Multi-Sector Holdings"),
                             ("VLO", "Valero Energy &amp; Co", "Energy", "Oil &amp; Gas Refining &amp; Marketing"),
                             ("bad1", "Junk", "X", "Y")]))
    assert g["BRK-B"] == ["Financials", "Multi-Sector Holdings", "Berkshire Hathaway"]
    assert g["VLO"] == ["Energy", "Oil & Gas Refining & Marketing", "Valero Energy & Co"] and "BAD1" not in g
    assert UF.parse_wiki("<table><tr><th>Symbol</th></tr></table>") == {} and UF.parse_wiki("") == {}


def test_update_gics_keeps_old_page_when_fetch_fails_or_too_few(tmp_path, monkeypatch):
    monkeypatch.setattr(UF, "WIKI_MIN", {"500": 2, "400": 2, "600": 2})
    p = tmp_path / "gics.json"
    pages = {UF.WIKI["500"]: _wiki([("AAA", "A", "Energy", "Oil"), ("BBB", "B", "Energy", "Oil")]),
             UF.WIKI["400"]: _wiki([("CCC", "C", "Energy", "Oil"), ("AAA", "A2", "Energy", "Gas")]),
             UF.WIKI["600"]: _wiki([("DDD", "D", "Utilities", "Water"), ("EEE", "E", "Utilities", "Water")])}
    st = UF.update_gics(fetch=pages.get, path=p, today="2026-10-28")
    g = UF.load_gics(p)
    assert st["500"] == 2 and st["saved"] and g["d"] == "2026-10-28"
    assert g["s"]["AAA"] == ["500", "Energy", "Oil", "A"] and g["s"]["DDD"][0] == "600"          # 兩頁都有：先抓到的那頁
    def bad(u):
        if u == UF.WIKI["600"]:
            raise RuntimeError("HTTP 403")
        return _wiki([("ZZZ", "Z", "Energy", "Oil")]) if u == UF.WIKI["400"] else pages[u]
    st = UF.update_gics(fetch=bad, path=p, today="2026-10-29")
    g2 = UF.load_gics(p)
    assert st["600"].startswith("RuntimeError: HTTP 403") and "只有 1 家" in st["400"] and "saved" not in st
    assert g2 == g                                                                               # 抓不到、家數不夠：沿用舊的、不改檔


def _F(rev0=100.0, g=0.2, om=0.25, ni=0.1, eq=1000.0, n=8):
    """n 季、營收每年成長 g（季營收照年成長換算）、營業利益率 om、淨利率 ni、股東權益 eq（百萬美元）。"""
    ends = [f"{2024 + i // 4}-{('03-31', '06-30', '09-30', '12-31')[i % 4]}" for i in range(n)]
    q = []
    for i, e in enumerate(ends):
        rv = rev0 * (1 + g) ** (i / 4)
        q.append([e, e, rv, rv * 0.5, rv * om, rv * ni, 1.0, eq])
    return {"q": q}


def test_peer_row_metrics():
    from datetime import date, timedelta
    ds = [(date(2025, 3, 1) + timedelta(days=k)).isoformat() for k in range(0, 400, 7)]
    px = {"d": ds, "c": [100.0 + k for k in range(len(ds))]}
    r = UF.peer_row("AAA", _F(), 5e9, px)
    assert r[0] == "AAA" and r[1] == 50.0                                                       # 億美元
    assert r[2] == pytest.approx(0.2, abs=1e-3) and r[3] == pytest.approx(0.25) and r[4] is not None
    ni4 = sum(x[5] for x in _F()["q"][-4:])
    assert r[5] == round(5e9 / (ni4 * 1e6), 1)
    k = max(j for j, d in enumerate(ds) if d <= (date.fromisoformat(ds[-1]) - timedelta(days=365)).isoformat())
    assert r[6] == round(px["c"][-1] / px["c"][k] - 1, 4)
    assert UF.peer_row("X", None, None, None) == ["X", None, None, None, None, None, None, None]
    old = {**px, "d": [(date.fromisoformat(d) + timedelta(days=400)).isoformat() for d in ds]}
    assert UF.peer_row("OLD", _F(), 5e9, old)[2:6] == [None, None, None, None]                  # 最近一季停在一年多以前：不拿舊的充數
    f = _F(ni=-0.1)
    assert UF.peer_row("L", f, 5e9, None)[5] is None                                            # 虧損：本益比不算


def test_peers_nearest_market_cap_in_same_sub_industry():
    gics = {c: ["500", "Energy", "Refining", c] for c in ("A", "B", "C", "D", "E", "F", "G", "H")}
    gics["Z"] = ["500", "Energy", "Drilling", "Z"]
    cap = {"A": 100e9, "B": 80e9, "C": 50e9, "D": 30e9, "E": 20e9, "F": 10e9, "G": 5e9, "H": 1e9, "Z": 49e9}
    scr = {c: ["NYSE", "Energy", "x", "US", "2000", v] for c, v in cap.items()}
    nosec = {"F"}
    p = UF.peers("D", gics, scr, lambda k: None if k in nosec else _F(), lambda k: None)
    got = [r[0] for r in p["rows"]]
    assert p["ind"] == "Refining" and p["sec"] == "Energy" and p["n"] == 8 and p["rk"] == 4
    assert "D" in got and "Z" not in got and "F" not in got and len(got) == UF.PEER_N            # 沒有季報的跳過、別的細產業不算
    assert got == sorted(got, key=lambda c: -cap[c])                                             # 依市值大到小
    assert set(got) == {"B", "C", "D", "E", "G", "A"}                                            # 對數市值最接近的 5 家
    assert UF.peers("Q", gics, scr, lambda k: _F(), lambda k: None) is None                      # 不在 S&P 1500
    few = {"D": gics["D"], "E": gics["E"]}
    assert UF.peers("D", few, scr, lambda k: _F(), lambda k: None) is None                       # 不到 PEER_MIN 家


def test_fresh_caps_follow_the_price_since_the_screener_day():
    scr = {"A": ["NYSE", "x", "y", "US", 2000, 100.0], "B": ["NYSE", "x", "y", "US", 2000, 50.0], "C": ["NYSE", "x", "y", "US", 2000, 10.0]}
    px = {"A": {"d": ["2026-12-11", "2026-12-18"], "c": [20.0, 22.0]}, "C": {"d": ["2026-11-02"], "c": [5.0]}}
    out, d = UF.fresh_caps(scr, "2026-12-13", ["A", "B", "C", "Q"], px.get)
    assert out["A"][5] == pytest.approx(110.0) and d == "2026-12-18"
    assert out["B"][5] == 50.0 and out["C"][5] == 10.0 and scr["A"][5] == 100.0                   # 沒有日線、日線太舊的照原本；原本那份不改
    assert UF.fresh_caps(scr, None, ["A"], px.get) == (scr, None)


def test_save_keeps_old_file_when_no_company_has_reports(tmp_path, capsys):
    """資料分支沒拉到 → 一家季報都沒有：舊檔有內容就不寫（體檢第 6 條）；沒有舊檔照寫。"""
    p = tmp_path / "fin.json"
    full = {"ver": UF.VER, "made": "2026-10-24", "sec": "2026-10-24", "codes": ["VLO"], "s": {"VLO": UF.summary(_doc())}}
    empty = {**full, "made": "2026-10-31", "sec": None, "s": {}}
    assert UF.save(full, p)
    assert not UF.save(empty, p)
    assert UF.load(p)["s"]["VLO"] and "保留舊檔" in capsys.readouterr().out
    q = tmp_path / "new.json"
    assert UF.save(empty, q) and UF.load(q)["s"] == {}


def test_q4_eps_keeps_right_number_for_companies_with_preferred_stock():
    """有特別股的公司（COHR 2024-06：全年減前三季 −0.52 是對的）：淨利 ÷ 倒推的股數會把對的改成 −1.07；用封面股數、扣掉特別股股利判斷就不會。"""
    q = [["2023-09-30", "", None, None, None, -67.5, -0.65], ["2023-12-31", "", None, None, None, -27.0, -0.38], ["2024-03-31", "", None, None, None, -13.2, -0.29],
         ["2024-06-30", "", None, None, None, -48.4, -0.52], ["2024-09-30", "", None, None, None, 25.9, -0.04], ["2024-12-31", "", None, None, None, 103.4, 0.46]]
    a = [list(r) for r in q]
    UF._q4_eps(a, {"2024-06-30"}, lambda e: 152.0)
    assert a[3][6] == -0.52
    b = [list(r) for r in q]
    UF._q4_eps(b, {"2024-06-30"})                                        # 沒有封面股數：退回舊算法
    assert b[3][6] < -0.9
    c = [["2025-03-31", "", None, None, None, 10.0, 0.10], ["2025-06-30", "", None, None, None, 11.0, 0.11], ["2025-09-30", "", None, None, None, 12.0, 0.06],
         ["2025-12-31", "", None, None, None, -20.0, 0.83], ["2026-03-31", "", None, None, None, 20.0, 0.10]]
    sh = {"2025-03-31": 100, "2025-06-30": 100, "2025-09-30": 200, "2025-12-31": 200, "2026-03-31": 200}
    UF._q4_eps(c, {"2025-12-31"}, sh.get)                                # 股數一年多一倍：減出來 +0.83，其實虧錢
    assert c[3][6] == -0.1


# ── 個股卡補的項目（VER 4；docs/lab_uscard80_plan.md 第 8 節）──

def _card_x(**kw):
    """每季一列（2024 四季；第四季只有全年）→ secfin.CARD_TAGS 的樣子。kw＝{項目: 每季的值（全年＝四季合計）}。"""
    S = [("2024-01-01", "2024-03-31", "2024-05-01"), ("2024-04-01", "2024-06-30", "2024-08-01"), ("2024-07-01", "2024-09-30", "2024-11-01")]
    out = {}
    for t, v in kw.items():
        out[t] = [[a, b, v[i], fd, "10-Q"] for i, (a, b, fd) in enumerate(S)] + [["2024-01-01", "2024-12-31", sum(v), "2025-02-20", "10-K"]]
    return out


def _pt(x):
    return {r[0][5:7]: r[UF.PT] for r in x["q"] if r[0] < "2025"}


def test_extra_fills_pretax_reported_or_from_tax():
    doc = _doc()                                                                                  # 淨利＝營收的一成：10、11、12、13 百萬
    a = UF.summary(doc, x=_card_x(**{UF.PT_TAGS[0]: [20e6, 21e6, 22e6, 23e6]}))
    assert _pt(a) == {"03": 20.0, "06": 21.0, "09": 22.0, "12": 23.0}                             # 第四季＝全年 − 前三季
    b = UF.summary(doc, x=_card_x(IncomeTaxExpenseBenefit=[2e6, 2e6, 3e6, 3e6]))
    assert _pt(b) == {"03": 12.0, "06": 13.0, "09": 15.0, "12": 16.0}                             # 沒有申報稅前淨利：淨利 ＋ 所得稅
    c = UF.summary(doc)
    assert _pt(c) == {"03": None, "06": None, "09": None, "12": None} and all(len(r) == 13 for r in c["q"])
    assert [r[:11] for r in a["q"]] == [r[:11] for r in c["q"]]                                    # 原本有的數字不動


def test_extra_equity_takes_out_minority_and_only_fills_blanks():
    doc = _doc()
    f = doc["f"]
    f["StockholdersEquity"] = [r for r in f["StockholdersEquity"] if r[1] < "2024-07"]             # 後面幾季公司改報含少數股權的合計
    t = [("2024-06-29", "2024-08-01"), ("2024-09-28", "2024-11-01"), ("2024-12-31", "2025-02-20")]
    x = {UF.EQ_ALL: [["", e, 600e6, fd, "10-Q"] for e, fd in t], UF.EQ_NCI: [["", "2024-09-28", 50e6, "2024-11-01", "10-Q"]],
         "PreferredStockValue": [["", "2024-12-31", 40e6, "2025-02-20", "10-K"]]}
    q = {r[0]: r for r in UF.summary(doc, x=x)["q"]}
    assert q["2024-06-30"][7] == 510.0                                                            # 本來就有的不改
    assert q["2024-09-30"][7] == 550.0                                                            # 600 − 少數股權 50
    assert q["2024-12-31"][7] is None                                                             # 少數股權超過 2%、那一季沒有列：不猜
    assert q["2024-12-31"][UF.PREF] == 40.0


def test_fourth_quarter_eps_from_average_shares_when_not_filed():
    """FCX：年報沒有申報稀釋後 EPS，減不出第四季 → 淨利 ÷ 平均稀釋後股數。"""
    doc = _doc()
    doc["f"]["EarningsPerShareDiluted"] = [r for r in doc["f"]["EarningsPerShareDiluted"] if r[4] != "10-K"]
    assert {r[0]: r[6] for r in UF.summary(doc)["q"]}["2024-12-31"] is None
    x = _card_x(**{UF.DSH: [10e6, 10e6, 10e6, 10e6]})
    x[UF.DSH][-1][2] = 10e6                                                                       # 平均股數：全年是平均，不是合計
    q = {r[0]: r for r in UF.summary(doc, x=x)["q"]}
    assert q["2024-12-31"][6] == pytest.approx(1.3, abs=0.02)                                     # 13 百萬 ÷ 10 百萬股


def test_q4_eps_kept_when_average_shares_agree():
    """AVAV：季底以後才併購發新股，封面股數多一倍；減出來的和平均股數算的一樣就不改。"""
    q = [["2024-07-31", "2024-09-01", 1, 1, 1, 20.0, 0.8, 1], ["2024-10-31", "2024-12-01", 1, 1, 1, 20.0, 0.8, 1],
         ["2025-01-31", "2025-03-01", 1, 1, 1, 20.0, 0.8, 1], ["2025-04-30", "2025-06-24", 1, 1, 1, 15.0, 0.6, 1]]
    a, b = [list(r) for r in q], [list(r) for r in q]
    cov = (lambda e: 50.0 if e >= "2025-04" else 25.0)
    UF._q4_eps(a, {"2025-04-30"}, cov, lambda e: 25.0)
    assert a[-1][6] == 0.6
    UF._q4_eps(b, {"2025-04-30"}, cov)                                                            # 沒有平均股數＝照舊的做法
    assert b[-1][6] != 0.6


def test_carry_keeps_last_values_only_where_blank():
    F = {"q": [["2024-03-31", "2024-05-01", 1, 1, 1, 1, 1, None, None, None, None, None, None], ["2024-06-30", "2024-08-01", 1, 1, 1, 1, 1, 9.0, None, None, None, 3.0, None]]}
    old = {"A": {"q": [["2024-03-31", "2024-05-01", 1, 1, 1, 1, 1, 8.0, None, None, None, 2.0, 0.5], ["2024-06-30", "2024-08-01", 1, 1, 1, 1, 1, 7.0, None, None, None, 1.0, None]]}}
    UF._carry(lambda k: F, ["A"], old)
    assert [(r[7], r[UF.PT], r[UF.PREF]) for r in F["q"]] == [(8.0, 2.0, 0.5), (9.0, 3.0, None)]
    UF._carry(lambda k: None, ["B"], old)                                                         # 讀不到的公司不會當掉


def test_carry_net_income_eps_and_depositary_shares():
    """淨利、EPS 也沿用；第四季 EPS 用上一份修過的（營收、淨利都一樣才用）；存託憑證（ONC 一股＝13 股）換回普通股；中間有分割的 EPS 不沿用。"""
    row = (lambda e, rev, ni, eps: [e, e, rev, None, None, ni, eps, None, None, None, None, None, None])
    F = (lambda: {"sd": "2026-12-19", "q": [row("2025-09-30", 10.0, None, None), row("2025-12-31", 11.0, 2.0, .9), row("2026-03-31", 12.0, 3.0, .3)]})
    old = {k: {"sd": "2026-12-12", "q": [row("2025-09-30", 10.0, 1.0, .1 * n), row("2025-12-31", 11.0, 2.0, .2 * n), row("2026-03-31", 12.0, 2.5, .7 * n)]} for k, n in (("A", 1), ("ONC", 13))}
    for k in old:
        a = F()
        UF._carry(lambda _: a, [k], old)
        assert [(r[5], r[6]) for r in a["q"]] == [(1.0, .1), (2.0, .2), (3.0, .3)], k
    a = F()
    UF._carry(lambda _: a, ["A"], old, lambda _: [["2026-12-15", 2.0]])
    assert [(r[5], r[6]) for r in a["q"]] == [(1.0, None), (2.0, .9), (3.0, .3)]


def test_supplement_newer_than_the_weekly_file_does_not_add_half_a_quarter():
    """PAYX：補充是當天抓的、每週那一份還沒有 12/22 公布的那一季 → 不要多出一季只有淨利的。"""
    doc = _doc()
    top = max(r[3] for v in doc["f"].values() for r in v)
    n = [r[0] for r in UF.summary(doc)["q"]]
    x = {"NetIncomeLossAvailableToCommonStockholdersBasic": [["2030-01-01", "2030-03-31", 5e6, "2030-05-01", "10-Q"]]}
    assert top < "2030" and [r[0] for r in UF.summary(doc, x=x)["q"]] == n


def test_build_without_contact_email_keeps_the_last_supplement(monkeypatch):
    """沒有設 SEC_CONTACT_EMAIL 或全部沒抓到：稅前淨利沿用上一份存檔，不會把好的洗成空的；同業那幾列也是。"""
    from arm.lab import secfin as SF
    from arm.lab import ussxdata as UD
    G = {k: ["500", "資訊", "軟體", k] for k in ("AA", "BB", "CC", "DD")}
    doc = _doc()
    q = UF.summary(doc)["q"]
    px = {"d": [q[-1][1]], "c": [100.0], "spl": []}
    monkeypatch.setattr(SF, "load", lambda c: {**doc, "cik": 1})
    monkeypatch.setattr(UD, "load_px", lambda c: px)
    monkeypatch.setattr(UD, "load_screen", lambda: {k: [None] * 5 + [c] for k, c in zip(G, (4e10, 3e10, 2e10, 1e10))})
    monkeypatch.setattr(UD, "load_meta", lambda: {"screen": q[-1][1]})
    monkeypatch.setattr(UF, "load_gics", lambda: {"s": G, "d": "2026-12-19"})
    monkeypatch.setattr(UF, "codes_for", lambda L: ["AA"])
    monkeypatch.setattr(UF, "load", lambda path=None: {})
    kw = dict(made="2026-12-24", name_fetch=lambda: {})
    first = UF.build({}, card_fetch=None, **kw)
    first["s"]["AA"]["q"][-1][UF.PT] = 7.0
    for r in first["s"]["AA"]["peer"]["rows"]:
        r[7] = .25
    monkeypatch.setattr(UF, "load", lambda path=None: first)
    for fetch in (None, lambda cs, ck: {}):
        d = UF.build({}, card_fetch=fetch, **kw)["s"]["AA"]
        assert d["q"][-1][UF.PT] == 7.0 and all(r[7] == .25 for r in d["peer"]["rows"]) and len(d["peer"]["rows"]) == 4


def test_peer_group_counts_companies_outside_the_index():
    F = _F()
    fd = F["q"][-1][1]
    G = {k: [t, "資訊", "軟體", k] for k, t in (("AA", "500"), ("BB", "500"), ("CC", "400"), ("DD", "x"))}
    scr = {k: [None] * 5 + [1e10 * i] for i, k in enumerate(G, 1)}
    P = UF.peers("AA", G, scr, lambda k: F, lambda k: {"d": [fd], "c": [250.0]})
    assert P["n"] == 4 and P["nx"] == 1 and P["rk"] == 4


def test_peers_list_one_share_class_per_company_and_use_cover_shares():
    G = {k: ["x", "x", "S", n] for k, n in (("GOOGL", "Alphabet Inc. (Class A)"), ("GOOG", "Alphabet Inc. (Class C)"), ("META", "Meta"),
                                            ("FOX", "Fox Corp (Class B)"), ("FOXA", "Fox Corp (Class A)"), ("CBOE", "Cboe"))}
    scr = {k: [None] * 5 + [c] for k, c in (("GOOGL", 9e11), ("GOOG", 9e11), ("META", 8e11), ("FOX", 2e10), ("FOXA", 3e10))}
    F = _F()
    fd = F["q"][-1][1]                                                                             # 最近一季的公布日
    F["sh"] = [[fd, fd, 100.0]]
    px = {"d": [fd], "c": [250.0]}
    P = UF.peers("GOOGL", G, scr, lambda k: F, lambda k: px)
    ks = [r[0] for r in P["rows"]]
    assert "GOOG" not in ks and ks.count("FOXA") == 1 and "FOX" not in ks
    assert next(r for r in P["rows"] if r[0] == "CBOE")[1] == 250.0                                # 篩選器沒有：100 百萬股 × 250


def test_card_facts_retries_and_skips_companies_without_cik():
    from arm.lab import secfin as SF
    n = {}

    def fetch(cik):
        n[cik] = n.get(cik, 0) + 1
        if cik == 2 or n[cik] == 1:
            raise OSError("x")
        return {"facts": {"us-gaap": {UF.PT_TAGS[0]: {"units": {"USD": [
            {"start": "2024-01-01", "end": "2024-03-31", "val": 5, "filed": "2024-05-01", "form": "10-Q"}]}}}}}
    import time as _t
    o = _t.sleep
    try:
        _t.sleep = lambda s: None
        d = SF.card_facts(["A", "B", "C"], {"A": 1, "B": 2}, fetch=fetch)
    finally:
        _t.sleep = o
    assert list(d) == ["A"] and d["A"][UF.PT_TAGS[0]][0][2] == 5 and n == {1: 2, 2: 3}
    assert SF.card_facts(["A"], {"A": 1}, email="") == {}                                          # 沒有聯絡信箱＝不抓
