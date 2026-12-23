"""美股漲跌家數（arm/lab/usbreadth.py）：成分股期間、分割還原、成交金額與點數、報價補當天（盤中不收）。"""
import pytest

from arm.lab import usbreadth as U


def test_parse_spans():
    text = "ticker,start_date,end_date\nAAL,1996-01-02,1997-01-15\nBRK.B,2010-02-16,\nA,2000-06-05,\n"
    assert U.parse_spans(text) == [("AAL", "1996-01-02", "1997-01-15"), ("BRK-B", "2010-02-16", None),
                                   ("A", "2000-06-05", None)]


def _chart(days, closes, vols, splits=None, off=-14400):
    import calendar
    ts = [calendar.timegm(tuple(int(x) for x in d.split("-")) + (13, 30, 0)) for d in days]
    ev = {}
    for d, num, den in (splits or []):
        t = calendar.timegm(tuple(int(x) for x in d.split("-")) + (13, 30, 0))
        ev[str(t)] = {"date": t, "numerator": num, "denominator": den}
    return {"chart": {"result": [{"meta": {"gmtoffset": off}, "timestamp": ts,
                                  "events": {"splits": ev} if ev else {},
                                  "indicators": {"quote": [{"close": closes, "volume": vols}]}}]}}


def test_parse_chart_split_factor():
    doc = _chart(["2020-08-28", "2020-08-31", "2020-09-01"], [125.0, 129.0, None], [100, 200, 300],
                 splits=[("2020-08-31", 4, 1)])
    h = U.parse_chart(doc)
    assert h == {"2020-08-28": (125.0, 100.0, 4.0), "2020-08-31": (129.0, 200.0, 1.0)}   # 分割當天以後倍數 1


def test_aggregate_membership_gap_and_values():
    cal = ["2020-01-02", "2020-01-03", "2020-01-06", "2020-01-07", "2020-01-20"]
    spans = [("A", "2020-01-03", None), ("B", "2020-01-02", "2020-01-07"), ("C", "2020-01-02", None)]
    hist = {
        "A": {"2020-01-02": (10.0, 5, 1.0), "2020-01-03": (11.0, 5, 1.0), "2020-01-06": (11.0, 5, 1.0),
              "2020-01-07": (10.0, 10, 1.0), "2020-01-20": (12.0, 1, 1.0)},
        "B": {"2020-01-02": (20.0, 1, 2.0), "2020-01-03": (19.0, 2, 2.0), "2020-01-06": (21.0, 3, 2.0),
              "2020-01-07": (22.0, 4, 2.0)},
    }
    out = U.aggregate(spans, hist, cal)
    # 01-03：A 上漲（成分股從今天起）、B 下跌；01-06：A 平盤、B 上漲；01-07：A 下跌（B 已離開）；01-20：和前一筆隔 13 天 → 不算
    assert out["2020-01-03"] == [1, 1, 0, 55, 38, 1.0, 2.0, 2, 3]       # B 點數＝(19−20)×2
    assert out["2020-01-06"] == [1, 0, 1, 63, 0, 4.0, 0.0, 2, 3]
    assert out["2020-01-07"] == [0, 1, 0, 0, 100, 0.0, 1.0, 1, 2]
    assert "2020-01-02" not in out and "2020-01-20" not in out          # 沒有前一天／隔太久


def test_day_row_skips_intraday_and_thin():
    q = {"A": {"t": "2026-10-19", "chg": 1.0, "px": 10.0, "vol": 5, "st": "POST"},
         "B": {"t": "2026-10-19", "chg": -2.0, "px": 20.0, "vol": 1, "st": "PRE"},
         "C": {"t": "2026-10-19", "chg": 0.0, "px": 5.0, "vol": 2, "st": "CLOSED"}}
    assert U.day_row(q, ["A", "B", "C"], "2026-10-19") == [1, 1, 1, 50, 20, 1.0, 2.0, 3, 3]
    q["A"]["st"] = "REGULAR"
    assert U.day_row(q, ["A", "B", "C"], "2026-10-19") is None          # 盤中：A 不算，只剩 2/3 不到九成
    assert U.day_row(q, ["A", "B", "C"], "2026-10-20") is None


def test_parse_quotes():
    doc = {"quoteResponse": {"result": [
        {"symbol": "AAPL", "regularMarketTime": 1792526400, "gmtOffSetMilliseconds": -14400000,
         "regularMarketChange": 1.5, "regularMarketPrice": 250.0, "regularMarketVolume": 1000, "marketState": "POST"},
        {"symbol": "X", "regularMarketTime": None}]}}
    q = U.parse_quotes(doc)
    assert set(q) == {"AAPL"} and q["AAPL"]["chg"] == pytest.approx(1.5) and q["AAPL"]["st"] == "POST"
    assert q["AAPL"]["t"] == "2026-10-20"                                   # 美東 10/20 16:00


# ── 漏掉的日子補回來（2026-12-22：報價只有最近一天，漏跑的那幾天永遠補不到）──────────────────

def _gap_env(monkeypatch, have, cal, n=500):
    box = {"us_breadth": dict(have), "us_px_spx": {d: 1.0 for d in cal}}
    monkeypatch.setattr(U.HD, "load", lambda k: dict(box.get(k) or {}))
    monkeypatch.setattr(U.HD, "save", lambda k, src, d: box.__setitem__(k, dict(d)) or True)
    monkeypatch.setattr(U, "members_now", lambda: [f"S{i}" for i in range(n)])
    return box


def test_missing_days_skip_latest_and_old_ones():
    cal = {d: 1.0 for d in ("2026-08-03", "2026-12-15", "2026-12-16", "2026-12-17", "2026-12-18", "2026-12-21")}
    have = {"2026-07-31": [1], "2026-12-15": [1], "2026-12-16": [1]}
    assert U.missing_days(cal, have) == ["2026-12-17", "2026-12-18"]      # 最近一天用報價補；60 天以前的不補
    assert U.missing_days({}, have) == [] and U.missing_days(cal, {}) == []


def test_fill_gaps_adds_only_missing_days(monkeypatch):
    cal = ["2026-12-15", "2026-12-16", "2026-12-17", "2026-12-18", "2026-12-21"]
    old = [300, 200, 0, 1, 1, 1.0, 1.0, 500, 500]
    box = _gap_env(monkeypatch, {"2026-12-15": old, "2026-12-16": old}, cal)
    seen = []

    def fetch(s, start):
        seen.append(start)
        up = int(s[1:]) < 400                                              # 400 漲、100 跌
        return s, {d: (10.0 + (i if up else -i) * 0.1, 100.0, 1.0) for i, d in enumerate(cal)}
    assert U.fill_gaps(fetch=fetch) == 2
    b = box["us_breadth"]
    assert sorted(b) == cal[:4] and b["2026-12-16"] == old                 # 有的不動、最近一天不碰
    assert b["2026-12-17"][:3] == [400, 100, 0] and b["2026-12-17"][7:] == [500, 500]
    assert set(seen) == {"2026-12-07"}                                     # 只要近期的日線


def test_fill_gaps_writes_nothing_when_thin_or_out_of_time(monkeypatch):
    cal = ["2026-12-16", "2026-12-17", "2026-12-18"]
    h = {d: (10.0 + i, 1.0, 1.0) for i, d in enumerate(cal)}
    box = _gap_env(monkeypatch, {"2026-12-16": [1]}, cal)
    assert U.fill_gaps(fetch=lambda s, a: (s, h if int(s[1:]) < 400 else {})) == 0   # 八成有資料：不寫
    assert U.fill_gaps(budget_s=-1, fetch=lambda s, a: (s, h)) == 0                  # 時間到：不寫
    assert box["us_breadth"] == {"2026-12-16": [1]}


def test_fill_gaps_skips_a_day_whose_previous_close_is_missing(monkeypatch):
    """前一個交易日的收盤整批是空值（Yahoo 2026-12-22）：算出來是兩天的漲跌，不寫。"""
    cal = ["2026-12-15", "2026-12-16", "2026-12-17", "2026-12-18", "2026-12-21"]
    box = _gap_env(monkeypatch, {"2026-12-15": [1]}, cal)
    h = {d: (10.0 + i, 1.0, 1.0) for i, d in enumerate(cal) if d != "2026-12-17"}
    assert U.fill_gaps(fetch=lambda s, a: (s, h)) == 1
    assert sorted(box["us_breadth"]) == ["2026-12-15", "2026-12-16"]
