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
