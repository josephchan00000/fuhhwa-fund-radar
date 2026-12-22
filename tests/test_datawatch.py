"""資料停住的盯梢（arm/lab/datawatch.py）：每一份都登記、平常不誤報、停住會推播。"""
from datetime import date, datetime

from arm.lab import datawatch as W
from arm.lab import heatdata as HD
from arm.lab import store, valog


def test_every_heat_file_is_registered():
    miss = [n for p in (store.LAB / HD.KIND).glob("*.json.gz") if (n := p.name[:-8]) not in W.SKIP and W.rule(n) is None]
    assert not miss, f"新的資料檔要登記在 datawatch（平常最多落後幾天）或 SKIP：{miss}"


def test_other_files_have_the_field_we_watch():
    for f, (_, key, _n) in W.OTHER.items():
        assert W.period_end((store.read_json(f, {}) or {}).get(key)), f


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
    assert not W.is_late("不認得的檔", "2020-01-01", date(2026, 12, 22))


def test_push_line_only_new_ones_and_fridays():
    a, b = ["us_claims", "美國失業救濟金", "2026-12-05"], ["us_m2", "美國 M2", "2026-09"]
    assert W.push_line(None, None, "2026-12-22") is None and W.push_line([a], [a], "2026-12-22") is None
    assert W.push_line([a, b], [a], "2026-12-22") == "資料停住：美國 M2（停在 9 月），來源可能壞了，要修。"
    assert "失業救濟金（停在 12/5）" in W.push_line([a, b], [a, b], "2026-12-18")          # 週五全部再列一次
    e = [["us_etf_XLB", "美股類股 ETF", "2026-12-01"], ["us_etf_XLC", "美股類股 ETF", "2026-12-01"]]
    assert W.push_line(e, None, "2026-12-22").count("美股類股 ETF") == 1


def test_valog_carries_the_line():
    rec = {"todo": {"d": "2026-12-23", "items": []}, "dwl": "資料停住：X（停在 12/5），來源可能壞了，要修。"}
    assert rec["dwl"] in valog.push_lines(rec) and len(valog.push_lines({"todo": rec["todo"]})) == 1


def test_check_reads_real_files():
    out = W.check(datetime(2026, 12, 22, 23, 0))
    assert all(len(x) == 3 for x in out)
