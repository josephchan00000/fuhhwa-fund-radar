"""一個網站壞掉不拖垮其他（2026-12-17～22 那斯達克網站一直逾時，美股景氣那一步用完 420 秒、排在後面的都沒抓）。"""
import importlib.util
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


def _mod():
    sp = importlib.util.spec_from_file_location("fetch_heat_us", ROOT / "scripts" / "fetch_heat_us.py")
    m = importlib.util.module_from_spec(sp)
    sp.loader.exec_module(m)
    return m


def test_run_gives_up_on_a_stuck_source_even_if_it_swallows_errors(capsys):
    m = _mod()

    def stuck():
        while True:
            try:
                time.sleep(5)
            except Exception:                                  # noqa: BLE001 —— 抓取程式常這樣寫
                pass
    t0 = time.time()
    assert m.run("卡住", stuck, limit=0.3) is False
    assert time.time() - t0 < 2 and "超過" in capsys.readouterr().out
    assert m.run("正常", lambda: 1, limit=0.3) is True
    time.sleep(0.4)                                            # 鬧鐘有拿掉


@pytest.fixture
def daily(monkeypatch):
    """daily() 全部換成假的來源：→ (模組, 依序跑到的名稱, 存過的狀態)。"""
    m = _mod()
    ran, saved = [], []
    monkeypatch.setattr(m, "today_tw", lambda: __import__("datetime").date(2026, 12, 22))
    state = {}
    monkeypatch.setattr(m.HD, "load", lambda k: dict(state) if k == "_state_us" else {"2026-12-21": 1.0, "2026-09": 1.0})
    monkeypatch.setattr(m.HD, "save", lambda k, src, d: saved.append((k, dict(d))) or state.update(d) or True)
    monkeypatch.setattr(m.HD, "waiting", lambda *a: False)
    monkeypatch.setattr(m.U, "latest_us_close_day", lambda: "2026-12-21")
    monkeypatch.setattr(m, "lppls_update", lambda: ran.append("lppls"))
    monkeypatch.setattr(m, "run", lambda name, fn, *a, limit=None, **k: ran.append(name) or bool(limit) and name != "us_h41")
    return m, ran, saved


def test_slow_sources_run_last_and_state_is_saved_one_by_one(daily):
    m, ran, saved = daily
    m.daily()
    assert ran[-2:] == ["ins", "fwd_us"]                       # 都會問那斯達克網站的兩個排最後
    assert ran.index("us_breadth") < ran.index("ins") and ran.index("lppls") < ran.index("ins")
    ks = [k for k, _ in saved]
    assert set(ks) == {"_state_us"} and len(ks) > 20           # 抓好一個記一個
    assert "us_h15" in saved[-1][1] and "us_h41" not in saved[-1][1]   # 失敗的不記，下一班再抓


def test_no_new_source_after_total_time(daily, monkeypatch, capsys):
    m, ran, _ = daily
    monkeypatch.setattr(m, "TOTAL_S", -1)
    m.daily()
    assert ran == ["lppls"] and "這一班沒抓" in capsys.readouterr().out


def test_nasdaq_site_is_tried_once_per_run(monkeypatch):
    from arm.lab import fwdfetch as F
    n = []

    def bad(url, **k):
        n.append((k["retries"], k["timeout"]))
        raise RuntimeError(f"GET 失敗 {url}: The read operation timed out")
    monkeypatch.setattr(F, "_NQ_DOWN", [])
    monkeypatch.setattr(F, "get_bytes", bad)
    monkeypatch.setattr(F, "_get", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("x")))
    monkeypatch.setattr(F.urllib.request, "urlopen", lambda *a, **k: (_ for _ in ()).throw(OSError("y")))
    F.constituents("2026-12-22")
    F.constituents("2026-12-22")
    assert n == [(1, 45)]


def test_calendar_estimates_stop_after_two_nasdaq_failures():
    from datetime import date, timedelta
    from arm import calcons as C
    n = []

    def get(url):
        if "nasdaq" not in url:
            return b"[]"
        n.append(url)
        raise RuntimeError("GET 失敗")
    days = [date(2026, 12, 21) + timedelta(days=i) for i in range(4)]
    ev, log = C.fetch_events(days, get=get, pause=0)
    assert ev == [] and len(n) == C.NQ_BAD and any("不再試" in x for x in log)


def test_us_earnings_keep_yahoo_rows_when_nasdaq_is_down(tmp_path, monkeypatch):
    from arm.lab import earnusdata as D
    n, box = [], {}
    monkeypatch.setattr(D, "load", lambda p=None: {"s": {"AAA": {"at": "x"}}, "nq": {}, "nq_done": [], "at": "x"})
    monkeypatch.setattr(D, "save", lambda doc, p=None: box.update(doc) or True)
    monkeypatch.setattr(D, "nq_need", lambda *a: ["2026-12-15", "2026-12-16", "2026-12-17"])

    def nq(d):
        n.append(d)
        return d, None, "RuntimeError: GET 失敗 https://api.nasdaq.com: timed out"
    st = D.update(["AAA"], Y=object(), fetch=lambda Y, c, w, now: (c, None, "none"), nq_fetch=nq, made="2026-12-22")
    assert n == ["2026-12-15"] and box["codes"] == ["AAA"] and any("下一輪再補" in e for e in st["err"])
