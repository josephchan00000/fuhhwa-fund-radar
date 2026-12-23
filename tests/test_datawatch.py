"""資料停住的盯梢（arm/lab/datawatch.py）：每一份都登記、平常不誤報、停住會推播。"""
from datetime import date, datetime

from arm.lab import datawatch as W
from arm.lab import heatdata as HD
from arm.lab import store, valog


def test_every_heat_file_is_registered():
    miss = [n for p in (store.LAB / HD.KIND).glob("*.json.gz") if (n := p.name[:-8]) not in W.SKIP and W.rule(n) is None]
    assert not miss, f"新的資料檔要登記在 datawatch（平常最多落後幾天）或 SKIP：{miss}"


def test_missing_share_dividend_detail_is_reported(monkeypatch):
    """上市除權一週還沒有明細＝停住（配股換算會退回用量的）；都有＝不報。"""
    from arm.lab import collect
    assert W._stk_gap((store.read_json("stkdiv.json", {}) or {}).get("rows") or []) >= "2026-12-01"
    monkeypatch.setattr(collect, "stkdiv_want", lambda rows: [("2026-12-20", "2330"), ("2026-12-01", "2317")])
    assert W._stk_gap([]) == "2026-12-01"


def test_other_files_have_the_field_we_watch():
    for f, (_, get, _n) in W.OTHER.items():
        assert W.period_end(get(store.read_json(f, {}) or {})), f
    ks = sorted(HD.load("fwd_agg"))
    for name, parts in W.SPLIT.items():
        assert all(any((HD.load(name)[k] or {}).get(p) for k in ks[-5:]) for p in parts), name


def test_files_rewritten_every_day_are_judged_by_their_own_data(monkeypatch):
    """每次建頁都重寫的檔：寫檔日期永遠是今天，抓不到也看不出來，要看裡面資料的日期；兩個市場放同一檔的分開看。"""
    now = datetime(2026, 12, 22, 23, 0)
    docs = {"earn_us_raw.json": {"made": "2026-12-22", "s": {c: {"at": "2026-12-01"} for c in "ABC"}},
            "ks_live.json": {"made": "2026-12-22", "ser": {"a": {"d": ["2026-12-22"]}, "b": {"d": ["2026-12-01"]}}}}
    monkeypatch.setattr(store, "read_json", lambda f, d=None: docs.get(f, {"data_last": "2026-12-21", "made": "2026-12-21", "last": "2026-12-22"}))
    real = HD.load
    fw = {"2026-12-01": {"tw": 1, "spx": 1}, "2026-12-22": {"tw": 1}}
    monkeypatch.setattr(HD, "load", lambda n: fw if n == "fwd_agg" else real(n))
    out = {x[0]: x[2] for x in W.check(now)}
    assert out["earn_us_raw.json"] == out["ks_live.json"] == out["fwd_agg:spx"] == "2026-12-01"
    assert "fwd_agg:tw" not in out and "ytd_us.json" not in out


def test_period_end():
    assert W.period_end("2026-Q3") == date(2026, 9, 30) == W.period_end("2026-09")
    assert W.period_end("2025") == date(2025, 12, 31) and W.period_end("2026-12-05") == date(2026, 12, 5)
    assert W.period_end("abc") is None


def test_known_outages_are_caught_and_normal_lag_is_not():
    # 2026-12 實際發生過的
    assert W.is_late("us_claims", "2026-12-05", date(2026, 12, 27)) and not W.is_late("us_claims", "2026-12-05", date(2026, 12, 25))
    from arm.lab import heatfetch_us as U
    assert W.DAYS["us_claims"][1] > 7 + U.CLAIMS_LAG                                    # 備援要等修正值：下一週的數字最晚第 20 天才進來
    assert W.is_late("us_h15", "2026-12-10", date(2026, 12, 16)) and W.is_late("us_h41", "2026-12-09", date(2026, 12, 22))
    # 平常：週末、耶誕與元旦連假、農曆年（2027-02-04～02-10 休市）
    assert not W.is_late("us_px_spx", "2026-12-18", date(2026, 12, 21)) and not W.is_late("us_px_spx", "2026-12-24", date(2026, 12, 29))
    assert not W.is_late("margin", "2027-02-03", date(2027, 2, 12)) and W.is_late("margin", "2027-02-03", date(2027, 2, 17))
    assert not W.is_late("us_cp", "2026-09", date(2027, 3, 31))                          # 第 4 季企業獲利 3 月底才公布
    assert not W.is_late("不認得的檔", "2020-01-01", date(2026, 12, 22))


def test_kill_switch_file_over_the_lunar_new_year(monkeypatch):
    """2027-02-01 是年前最後一個交易日、2/11 才開市：不能報「策略熔斷停住」；真的停住還是要報。"""
    real = W.store.read_json
    at = lambda d: (lambda f, x=None: {"ser": {"tw_v3l": {"d": [d]}}} if f == "ks_live.json" else real(f, x))   # noqa: E731
    hit = lambda now: "ks_live.json" in [x[0] for x in W.check(now)]                      # noqa: E731
    monkeypatch.setattr(W.store, "read_json", at("2027-02-01"))
    assert not hit(datetime(2027, 2, 11, 7)) and not hit(datetime(2027, 2, 12, 7)) and hit(datetime(2027, 2, 24, 7))
    monkeypatch.setattr(W.store, "read_json", at("2026-12-22"))
    assert not hit(datetime(2026, 12, 29, 7)) and hit(datetime(2027, 1, 5, 7))


def test_push_line_only_new_ones_and_last_day_of_the_week():
    a, b = ["us_claims", "美國失業救濟金", "2026-12-05"], ["us_m2", "美國 M2", "2026-09"]
    assert W.push_line(None, None, "2026-12-22") is None and W.push_line([a], [a], "2026-12-22") is None
    assert W.push_line([a, b], [a], "2026-12-22") == "資料停住：美國 M2（停在 9 月），來源可能壞了，要修。"
    assert "失業救濟金（停在 12/5）" in W.push_line([a, b], [a, b], "2026-12-18")          # 一週最後一個交易日全部再列一次
    assert W.push_line([a], [a], "2026-12-24") and W.push_line([a], [a], "2026-12-31") and not W.push_line([a], [a], "2026-12-23")   # 週五休市的那幾週是週四
    e = [["us_etf_XLB", "美股類股 ETF", "2026-12-01"], ["us_etf_XLC", "美股類股 ETF", "2026-12-01"]]
    assert W.push_line(e, None, "2026-12-22").count("美股類股 ETF") == 1


def test_valog_carries_the_line():
    rec = {"todo": {"d": "2026-12-23", "items": []}, "dwl": "資料停住：X（停在 12/5），來源可能壞了，要修。"}
    assert rec["dwl"] in valog.push_lines(rec) and len(valog.push_lines({"todo": rec["todo"]})) == 1


def test_check_reads_real_files():
    out = W.check(datetime(2026, 12, 22, 23, 0))
    assert all(len(x) == 3 for x in out)


def test_one_file_per_day_folders_and_index_files_are_watched(monkeypatch):
    """集保、產業指數、分析師預估（一天一檔）與兩張加權指數檔：抓不到時也要列出來（2026-12-23 加權指數開盤停在 10/13 兩個多月沒人發現）。"""
    for k, (_, get, _n) in W.DIRS.items():
        assert W.period_end(get()), k
    late = {x[0] for x in W.check(datetime(2027, 3, 31, 12))}
    assert set(W.DIRS) | {"twii.json", "v3_tr.json"} <= late
    monkeypatch.setitem(W.DIRS, "tdcc", ("集保股權分散表", lambda: None, 13))
    assert "tdcc" in {x[0] for x in W.check(datetime(2026, 12, 23, 12))}
