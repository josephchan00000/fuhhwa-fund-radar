"""海外 ETF 持股不採用撞代號的台股中文名（2026-12-21 使用者：00421A 摩根日本）。

etfinfo 給 00421A（持日本股票）的快照，22 檔日股名稱被換成同 4 碼代號的台股名稱
（6861 睿生光電、1605 華新、2801 彰銀…）。規則見 arm/etfholdings.fix_overseas。
"""
import json
import subprocess
from pathlib import Path

import pytest

from arm import etfholdings as eh
from arm import fund_dashboard as fd
from arm import fund_intro

ROOT = Path(__file__).resolve().parent.parent
TW = {"6861", "1605", "2801", "2330", "6146", "4502"}       # 台股代號（測試用，不讀落檔）
PROFS = {
    "MITSUBISHI UFJ FINANCIAL GRO": {"intro": "三菱日聯簡介", "ticker": "8306", "country": "日本"},
    "TOYOTA MOTOR CORP": {"intro": "豐田簡介", "ticker": "7203", "country": "日本"},
    "Keyence Corp": {"intro": "基恩斯簡介", "ticker": "6861", "country": "日本"},
    "Disco Corp": {"intro": "迪思科簡介", "ticker": "6146", "country": "日本"},
    "華新": {"intro": "台灣華新麗華簡介", "ticker": "1605", "country": "臺灣"},
    "彰銀": {"intro": "台灣彰化銀行簡介", "ticker": "2801", "country": "台灣"},
    "台積電": {"intro": "台積電簡介", "ticker": "2330", "country": "台灣"},
}


def _h(sid, name, shares=100, weight=1.0):
    return {"stock_id": sid, "name": name, "shares": shares, "weight": weight}


def _jp_entry():
    """00421A 的縮小版：英文名多數，混著撞代號的台股中文名。"""
    return {"date": "2026-12-17", "src": "etfinfo", "prev_date": "2026-12-16", "prev_src": "etfinfo",
            "holdings": [_h("8306", "MITSUBISHI UFJ FINANCIAL GRO", 23800, 4.37),
                         _h("7203", "TOYOTA MOTOR CORP", 20200, 4.06),
                         _h("6501", "HITACHI LTD", 9600, 3.3),
                         _h("6758", "SONY GROUP CORP", 13100, 3.26),
                         _h("6098", "RECRUIT HOLDINGS CO LTD", 2900, 3.03),
                         _h("8316", "SUMITOMO MITSUI FINANCIAL GR", 15900, 2.81),
                         _h("8058", "耐特", 5100, 1.58),         # prev 有英文名
                         _h("1605", "華新", 2700, 0.53),         # prev 也是中文、簡介庫只有台股華新
                         _h("6861", "睿生光電", 2400, 2.23)],    # 簡介庫有同代號的日本公司
            "prev": {"8306": {"shares": 23800, "weight": 4.35, "name": "MITSUBISHI UFJ FINANCIAL GRO"},
                     "8058": {"shares": 5100, "weight": 1.5, "name": "MITSUBISHI CORP"},
                     "1605": {"shares": 2700, "weight": 0.53, "name": "華新"},
                     "2801": {"shares": 400, "weight": 0.04, "name": "彰銀"}}}


@pytest.fixture
def profs(monkeypatch):
    monkeypatch.setattr(fund_intro, "_profiles", lambda: PROFS)
    monkeypatch.setattr(eh, "_tw_codes", lambda: set(TW) | {"8058"})


def test_00421A_中文撞名改英文名_沒有就名稱待補(profs):
    e = _jp_entry()
    assert eh.is_overseas(e)
    assert eh.overseas_country(e) == "日本"
    f = eh.fix_overseas(e)
    names = {h["stock_id"]: h["name"] for h in f["holdings"]}
    assert names["8058"] == "MITSUBISHI CORP"          # prev 同代號的英文名
    assert names["6861"] == "Keyence Corp"             # prev 沒有 → 簡介庫同代號、同國別的公司
    assert names["1605"] == eh.NAME_TBD                # 都沒有 → 名稱待補（不採用台股華新）
    assert names["8306"] == "MITSUBISHI UFJ FINANCIAL GRO"
    assert f["prev"]["2801"]["name"] == eh.NAME_TBD     # 出清列（只在 prev）一樣修
    assert f["prev"]["8058"]["name"] == "MITSUBISHI CORP"
    assert e["holdings"][6]["name"] == "耐特"            # 不改呼叫端的物件


def test_台股_etf_的中文名不受影響(profs):
    e = {"date": "2026-12-17", "holdings": [_h("2330", "台積電"), _h("1605", "華新"),
                                            _h("6781", "AES-KY"), _h("6146", "耕興")]}
    assert not eh.is_overseas(e)
    assert eh.fix_overseas(e) is e
    # 合併時也不動
    m = eh.merge({"etfs": {}}, {"0050": e})
    assert [h["name"] for h in m["etfs"]["0050"]["holdings"]] == ["台積電", "華新", "AES-KY", "耕興"]


def test_合併時就修_且不拿台股報價與產業別(profs):
    e = _jp_entry()
    old = {"date": "2026-12-16", "src": "etfinfo",
           "holdings": [_h(k, v["name"], v["shares"], v["weight"]) for k, v in e["prev"].items()]
           + [_h("7203", "TOYOTA MOTOR CORP"), _h("6501", "HITACHI LTD")]}
    new = {k: e[k] for k in ("date", "src", "holdings")}
    m = eh.merge({"etfs": {"00421A": old}}, {"00421A": new})
    assert m["etfs"]["00421A"]["prev"]["8058"]["name"] == "MITSUBISHI CORP"
    names = {h["stock_id"]: h["name"] for h in m["etfs"]["00421A"]["holdings"]}
    assert names["8058"] == "MITSUBISHI CORP"
    assert names["1605"] == eh.NAME_TBD and names["6861"] == "Keyence Corp"
    quotes = {"1605": {"close": 28.9, "change": -0.25, "name": "華新"},          # 台股報價（沒有 ccy）
              "8306": {"close": 2000.0, "change": 20.0, "ccy": "JPY"}}           # 海外報價
    det = eh.contributions(m["etfs"]["00421A"], quotes, {"1605": "電器電纜"}, pd="2026-12-18",
                           names={"2801": "彰銀"})
    rows = {r["stock_id"]: r for r in det["all"]}
    assert rows["1605"]["close"] is None and rows["1605"]["industry"] is None
    assert rows["8306"]["chg_pct"] is not None
    out = {r["stock_id"]: r for r in det["dropped"]}
    assert out["2801"]["name"] == eh.NAME_TBD and out["2801"]["close"] is None


def test_建頁端修已落檔的_detail(profs):
    """main 上已落檔的 detail（名稱是台股的、帶台股收盤）——建頁時就修，不必等 CI 重抓。"""
    e = _jp_entry()
    e["detail"] = {"date": "2026-12-17", "pd": "2026-12-18",
                   "all": [{"stock_id": "1605", "name": "華新", "weight": 0.53, "chg_pct": -0.86,
                            "contrib": -0.005, "close": 28.9, "qd": "2026-12-18", "industry": "電器電纜"},
                           {"stock_id": "8306", "name": "MITSUBISHI UFJ FINANCIAL GRO", "weight": 4.37,
                            "chg_pct": 1.0, "contrib": 0.044, "close": 2000.0, "ccy": "JPY",
                            "qd": "2026-12-18"}],
                   "moves": [{"stock_id": "6861", "name": "睿生光電", "m_shares": 100, "amount": 14200,
                              "kind": "add", "industry": "生技醫療業"}],
                   "amount_basis": "amount", "total_contrib": 0.039}
    det = eh.view({"etfs": {"00421A": e}}, "00421A")
    rows = {r["stock_id"]: r for r in det["all"]}
    assert rows["1605"]["name"] == eh.NAME_TBD and rows["1605"]["close"] is None
    assert rows["1605"]["industry"] is None
    assert rows["8306"]["close"] == 2000.0                 # 外幣報價照留
    assert det["moves"][0]["name"] == "Keyence Corp" and det["moves"][0]["amount"] is None
    assert det["amount_basis"] == "shares" and det["total_contrib"] == 0.04
    assert det["ovs"] == "日本"


def test_海外持股不套台灣簡介_台股持股也不套日本簡介(profs):
    idx = fund_intro.intro_index()
    # 海外檔：6861 只配日本 Keyence；1605 只有台股華新 → 沒有簡介
    assert fund_intro.pick_intro("6861", "睿生光電", overseas=True, country="日本", idx=idx) == "基恩斯簡介"
    assert fund_intro.pick_intro("1605", eh.NAME_TBD, overseas=True, country="日本", idx=idx) is None
    assert fund_intro.pick_intro("1605", "華新", overseas=True, country="日本", idx=idx) is None
    # 台股檔：6146 耕興不可套日本 Disco；1605 華新照舊
    assert fund_intro.pick_intro("6146", "耕興", idx=idx) is None
    assert fund_intro.pick_intro("1605", "華新", idx=idx) == "台灣華新麗華簡介"
    # 帶交易所字尾的代號照舊不分國別
    assert fund_intro.pick_intro("8035 JP", "", idx=idx) is None
    assert fund_intro.pick_intro("8306 JP", "", idx=idx) == "三菱日聯簡介"


def test_儀表板簡介鍵分開_缺口檢查列名稱待補(profs, tmp_path, monkeypatch):
    e = _jp_entry()
    tw = {"date": "2026-12-17", "holdings": [_h("2330", "台積電"), _h("6861", "睿生光電"), _h("2317", "鴻海")]}
    doc = {"etfs": {"00421A": e, "00999A": tw}}
    payload = {c: fd._eh_payload(eh.view(doc, c), c) for c in doc["etfs"]}
    assert payload["00421A"]["ov"] == "日本" and "ov" not in payload["00999A"]
    intro = fd._eh_intros(payload)
    assert intro["@6861"] == "基恩斯簡介"              # 日股 6861
    assert "6861" not in intro                          # 台股 6861 睿生光電沒有簡介，不會拿到 Keyence
    assert "@1605" not in intro and intro["2330"] == "台積電簡介"
    # 缺口檢查：名稱待補的列用「代號（國別股票，名稱待補）」＋ country，15:33 班照代號查日本公司
    (tmp_path / "data").mkdir()
    (tmp_path / "data" / "etf_holdings.json").write_text(json.dumps(doc, ensure_ascii=False),
                                                       encoding="utf-8")
    monkeypatch.setattr(fund_intro, "ROOT", tmp_path)
    gaps = {g["sid"]: g for g in fund_intro.uncovered_etf_holdings()}
    assert gaps["1605"]["name"] == "1605（日本股票，名稱待補）" and gaps["1605"]["country"] == "日本"
    assert "6861" in gaps and "country" not in gaps["6861"]   # 台股 00999A 的 6861 睿生光電：缺台股簡介
    assert gaps["6861"]["etfs"] == ["00999A"]
    assert "8058" not in gaps or gaps["8058"]["name"] == "MITSUBISHI CORP"


def _main_doc():
    try:
        txt = subprocess.run(["git", "show", "origin/main:data/etf_holdings.json"], cwd=ROOT,
                             capture_output=True, text=True, timeout=60, check=True).stdout
        return json.loads(txt)
    except Exception:                                    # noqa: BLE001
        return None


def test_main_落檔的_00421A_修完沒有台股名():
    """用 origin/main 的現有 JSON 離線驗證：00421A 判為海外檔、其他檔都不是；修完沒有撞名的台股名稱。"""
    doc = _main_doc()
    if not doc or "00421A" not in (doc.get("etfs") or {}):
        pytest.skip("origin/main 沒有 00421A 落檔")
    ovs = [c for c, e in doc["etfs"].items() if eh.is_overseas(e)]
    assert ovs == ["00421A"]
    det = eh.view(doc, "00421A")
    bad = [r for r in det["all"] if r["name"] in ("睿生光電", "華新", "彰銀", "耕興", "台玻")]
    assert not bad
    assert all(r["close"] is None or r.get("ccy") for r in det["all"])


def test_日股用東京代號抓報價_不拿台股同代號(profs):
    e = _jp_entry()
    assert eh.ovs_qkey("8306", "日本") == "8306 JP"
    assert eh.ovs_qkey("8306 JP", "日本") is None and eh.ovs_qkey("8306", "台灣") is None
    keys = eh.overseas_quote_keys({"etfs": {"00421A": e, "0050": {"holdings": [_h("2330", "台積電")]}}})
    assert "8306 JP" in keys and "2801 JP" in keys and not any(k.startswith("2330") for k in keys)
    quotes = {"8306 JP": {"close": 2100.0, "change": 42.0, "ccy": "JPY", "date": "2026-12-22"},
              "8306": {"close": 50.0, "change": 5.0, "date": "2026-12-22"},          # 台股同代號
              "1605": {"close": 90.0, "change": 9.0, "date": "2026-12-22"}}
    det = eh.contributions(e, quotes, pd="2026-12-22", pending={"7203 JP"})
    row = {r["stock_id"]: r for r in det["all"]}
    assert row["8306"]["ccy"] == "JPY" and row["8306"]["close"] == 2100.0
    assert abs(row["8306"]["chg_pct"] - 2.04) < 0.01
    assert row["1605"]["chg_pct"] is None                    # 台股華新的漲跌不能套到日股 1605
    assert row["7203"]["pend"] is True


def test_籌碼雷達不收海外持股_ETF_並清掉舊分片(profs, tmp_path, monkeypatch):
    from arm.lab import collect, store
    monkeypatch.setattr(store, "LAB", tmp_path)
    doc = {"etfs": {"00421A": _jp_entry(),
                    "0050": {"date": "2026-12-17", "src": "x",
                             "holdings": [_h("2330", "台積電", 1000, 50.0)]}}}
    assert collect.overseas_etfs(doc) == {"00421A"}
    snaps = collect.snaps_from_holdings(doc, skip=None)
    assert "00421A" not in snaps["2026-12-17"] and "0050" in snaps["2026-12-17"]
    assert "8306" not in collect.names_from_holdings(doc)
    store.write("pos", "2026-12-10", {"date": "2026-12-10", "etf": {"00421A": {"h": {"8306": [1, 1]}},
                                                                    "0050": {"h": {"2330": [1, 1]}}}})
    store.write_json("names.json", {"8306": "MITSUBISHI UFJ FINANCIAL GRO", "6861": "KEYENCE",
                                    "1605": "華新", "2330": "台積電"})
    store.write_json("names_mkt.json", {"6861": "睿生光電"})
    assert collect.purge_overseas(doc, {"00421A"}) == 1
    assert set(store.read("pos", "2026-12-10")["etf"]) == {"0050"}
    nm = store.read_json("names.json")
    assert "8306" not in nm and nm["6861"] == "睿生光電" and nm["1605"] == "華新" and nm["2330"] == "台積電"


def test_被海外_ETF_蓋掉的中文名也要還原(profs, tmp_path, monkeypatch):
    """2026-12-22 審查：00421A 給過「武田藥品有限公司」「名稱待補」這種有中文字的名稱，只看有沒有中文字會漏掉。"""
    from arm.etfholdings import NAME_TBD
    from arm.lab import collect, store
    monkeypatch.setattr(store, "LAB", tmp_path)
    jp = _jp_entry()
    jp["holdings"] = jp["holdings"] + [_h("4502", "武田藥品有限公司", 10, 1.0), _h("4911", NAME_TBD, 10, 1.0), _h("2330", "JP CO", 1, 1.0)]
    doc = {"etfs": {"00421A": jp, "0050": {"date": "2026-12-17", "src": "x",
                                           "holdings": [_h("2330", "台積電", 1000, 50.0), _h("9999", NAME_TBD, 1, 1.0)]}}}
    assert "9999" not in collect.names_from_holdings(doc)
    store.write_json("names.json", {"4502": "武田藥品有限公司", "4911": NAME_TBD, "7203": NAME_TBD, "2330": "台積電股"})
    store.write_json("names_mkt.json", {"4502": "健信", "4911": "德英", "2330": "台積電"})
    collect.purge_overseas(doc, {"00421A"})
    assert store.read_json("names.json") == {"4502": "健信", "4911": "德英", "2330": "台積電股"}    # 台股 ETF 也持有的不動


def test_部位紀錄很長的_ETF_不會被自動整段刪掉(profs, tmp_path, monkeypatch):
    from arm.lab import collect, store
    monkeypatch.setattr(store, "LAB", tmp_path)
    monkeypatch.setattr(collect, "PURGE_MAX", 3)
    for i in range(1, 6):
        store.write("pos", f"2026-12-0{i}", {"date": f"2026-12-0{i}", "etf": {"0050": {"h": {"2330": [1, 1]}}}})
    assert collect.purge_overseas({"etfs": {}}, {"0050"}) == 0
    assert all("0050" in store.read("pos", f"2026-12-0{i}")["etf"] for i in range(1, 6))
