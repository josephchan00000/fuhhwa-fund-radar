"""一個網站壞掉不拖垮其他（2026-12-17～22 那斯達克網站一直逾時，美股景氣那一步用完 420 秒、排在後面的都沒抓）。"""
import importlib.util
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


def _mod(name="fetch_heat_us"):
    sp = importlib.util.spec_from_file_location(name, ROOT / "scripts" / f"{name}.py")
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


def test_source_limit_never_passes_the_step_timeout(daily, monkeypatch):
    """快到時限才輪到的來源，上限要跟著縮短；不然整支先被 workflow 砍掉。"""
    m, _, _ = daily
    lim = {}
    monkeypatch.setattr(m, "run", lambda name, fn, *a, limit=None, **k: lim.setdefault(name, limit) and True)
    t = iter([1000.0] + [1000.0 + 370.0] * 500)
    monkeypatch.setattr(m.time, "time", lambda: next(t))
    m.daily()
    assert max(v for v in lim.values() if v) <= m.HARD_S - 370
    assert m.LIMIT_S < m.TOTAL_S < m.HARD_S < 420


def test_stuck_parallel_requests_are_also_given_up():
    """平行請求卡住：放棄的那一刻會先等還在跑的請求收尾，要再叫一次才出得來。"""
    from concurrent.futures import ThreadPoolExecutor
    m = _mod()
    real = m.limits.signal.setitimer
    m.limits.signal.setitimer = lambda w, s, i=0: real(w, s, 0.3 if i else 0)     # 測試不等 10 秒

    def stuck():
        with ThreadPoolExecutor(max_workers=2) as ex:
            list(ex.map(time.sleep, [4] * 6))
    try:
        t0 = time.time()
        assert m.run("平行", stuck, limit=0.3) is False
        assert time.time() - t0 < 2
    finally:
        m.limits.signal.setitimer = real


def test_treasury_fills_yields_the_mirror_does_not_have_yet(monkeypatch):
    from arm.lab import heatfetch_us as U
    old = {"2026-12-09": [4.26, 4.38, 4.78, 4.92], "2026-12-10": [4.25, 4.36, 4.78, 4.93]}
    ust = {"2026-12-09": [9, 9, 9], "2026-12-10": [4.36, 4.78, 4.93], "2026-12-11": [4.4, 4.8, None]}
    assert U.fill_ust({}, old, ust) == {"2026-12-11": [None, 4.4, 4.8, None]}          # 有的不動，只補沒有的
    assert U.fill_ust({"2026-12-11": [4.2, None, 4.81, 5.0]}, old, ust)["2026-12-11"] == [4.2, 4.4, 4.81, 5.0]
    box = {"us_h15": old, "ust": ust}
    monkeypatch.setattr(U.HD, "load", lambda k: dict(box.get(k) or {}))
    got = {}
    monkeypatch.setattr(U, "_merge", lambda k, src, d: got.update({k: d}) or len(d))
    assert U.h15_ust() == 1 and list(got["us_h15"]) == ["2026-12-11"]


def test_fallbacks_run_even_when_the_mirror_hangs(daily, monkeypatch):
    """轉載站卡住（不是報錯）：補的那兩個是自己一個來源，照樣做；而且排在轉載站後面，轉載站給的空格也補得到。"""
    m, ran, _ = daily
    monkeypatch.setattr(m, "run", lambda name, fn, *a, limit=None, **k: ran.append(name) or name not in ("us_h15", "us_h41"))
    m.daily()
    assert ran.index("us_h15") < ran.index("us_h15_ust") and ran.index("us_h41") < ran.index("us_h41_fed")


def test_h41_due_waits_for_the_release():
    from arm.lab import heatfetch_us as U
    have = {"2026-12-09": [1.0, 2.0, 3.0]}
    assert U.h41_due(have, "2026-12-17") is None                 # 週四：12/16 那一期美東下午才公布
    assert U.h41_due(have, "2026-12-18") == "2026-12-16"         # 台北週五起就該有
    assert U.h41_due({**have, "2026-12-16": [1.0, None, 3.0]}, "2026-12-22") == "2026-12-16"    # 有空格＝還不算有
    assert U.h41_due({**have, "2026-12-16": [1.0, 2.0, 3.0]}, "2026-12-24") is None


X = "&#xa0;"


def _h41_page(day="Dec 16, 2026", ta="6,749,679", tga="924,399", tga5=None, oth="9,871"):
    """2026-12-17 那一期官方網頁的樣子（數字是真的，只留用得到的幾列）。"""
    return f"""<th>Wednesday<br>{day}</th> <td>Reserve Bank credit</td> {X} 6,698,964 + 6,044 + 196,854 6,703,575 <td>Others</td> {X} 1 - 161 - 2,971 1
<td>Currency in circulation</td> 11 2,524,291 + {X} 5,740 + 77,001 2,526,909 <td>Reverse repurchase agreements</td> <sup>12</sup> {X} 332,744 + 416 + 1,175 339,458
<td>Foreign official and international accounts</td> 330,700 - 1,071 + 1,974 329,587 <td>Others</td> {X}{X} 2,044 + 1,487 - 799 {oth}
<td>Treasury cash holdings</td> 353 {X} 0 + 5 353 <td>U.S. Treasury, General Account</td> 849,676 - 17,843 + 16,583 {tga} <td>Foreign official</td> 9,480 + 1 + 2 9,488
<td>Total assets</td> (0) {X} {ta} + 6,572 + 192,818 Note: <td>U.S. Treasury, General Account</td> {X} {tga5 or tga} + 101,374 + 62,982 <td>Foreign official</td> 9,488 + 1"""


def test_h41_official_page_parse_and_self_check():
    from arm.lab import heatfetch_us as U
    assert U.parse_h41(_h41_page()) == ("2026-12-16", [6749679.0, 924399.0, 9871.0])
    for bad in (_h41_page(tga5="924,398"), _h41_page(oth="9,000"), "<html>改版了</html>"):      # 兩處對不起來或改版：不寫
        with pytest.raises(RuntimeError):
            U.parse_h41(bad)


def test_h41_official_fills_every_missing_wednesday():
    """轉載站停了好幾週：最新一期之外，中間缺的也用公布日去找（週四，假日延到週五）。"""
    from arm.lab import heatfetch_us as U
    pages = {"current": _h41_page(), "20261211": _h41_page("Dec 9, 2026"), "20261203": _h41_page("Dec 2, 2026")}
    n = []

    def get(u):
        k = u.rstrip("/").rsplit("/", 1)[-1]
        n.append(k)
        if k not in pages:
            raise RuntimeError("GET 失敗 404")
        return pages[k]
    assert sorted(U.h41_official({"2026-11-25": [1, 1, 1]}, get)) == ["2026-12-02", "2026-12-09", "2026-12-16"]
    assert n == ["current", "20261210", "20261211", "20261203"]
    n.clear()
    assert U.h41_official({"2026-12-16": [1, 1, 1]}, get) == {} and n == ["current"]            # 轉載站沒停：只看一頁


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
    n.clear()

    def flaky(url):                                            # 一天好、一天壞：不是網站連不上，全部查完
        if "nasdaq" not in url:
            return b"[]"
        n.append(url)
        if len(n) % 2:
            raise RuntimeError("GET 失敗")
        return b"{}"
    C.fetch_events(days, get=flaky, pause=0)
    assert len(n) == len(days)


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
    assert n == ["2026-12-15", "2026-12-16"] and box["codes"] == ["AAA"] and any("下一輪再補" in e for e in st["err"])
    n.clear()                                             # 只有最早那一天壞（那天的網址固定回錯）：跳過它，後面照補，不能每一輪都卡在同一天
    D.update(["AAA"], Y=object(), fetch=lambda Y, c, w, now: (c, None, "none"), made="2026-12-22",
             nq_fetch=lambda d: nq(d) if d == "2026-12-15" else (n.append(d) or (d, [], "")))
    assert n == ["2026-12-15", "2026-12-16", "2026-12-17"] and box["nq_done"] == ["2026-12-16", "2026-12-17"]


# ── 2026-12-22 盤查的小問題 ─────────────────────────────────────────────────────

WIKI = """<table class="wikitable" id="constituents"><tr><th>Symbol</th><th>Security</th><th>GICS Sector</th><th>Date added</th></tr>
<tr><td><a href="x">MMM</a></td><td>3M</td><td>Industrials</td><td>1957-03-04</td></tr>
<tr><td>BRK.B</td><td>Berkshire</td><td>Financials</td><td>2010-02-16</td></tr><tr><td>NEW</td><td>New Co</td><td>Energy</td><td></td></tr></table>"""


def test_shiller_takes_the_data_file_not_the_first_xls():
    from arm.lab import heatfetch_us as U
    fig, ie = "//x/Fig3-1%20(1).xls?ver=1", "//x/ie_data.xls?ver=1"
    assert U.shiller_link(f'<a href="{fig}">圖</a><a href="{ie}">資料</a>') == ie
    assert U.shiller_link(f'<a href="{fig}">') == fig
    with pytest.raises(RuntimeError):
        U.shiller_link("<html></html>")


def test_wiki_added_dates():
    from arm.lab import fwdfetch as F
    assert F.parse_wiki_added(WIKI) == {"MMM": "1957-03-04", "BRK-B": "2010-02-16", "NEW": ""}
    assert F.parse_wiki_added("<html>改版</html>") == {}


def test_sp500_history_is_carried_forward_from_the_current_list():
    """歷史檔 2026-08 之後沒再更新：現有名單多的補一筆、少的在今天結束；看起來不對就不動。"""
    from arm.lab import insider as I
    base = [[f"A{i}", "2000-01-01", None] for i in range(500)] + [["OLD", "1990-01-01", "2001-01-01"]]
    now = {f"A{i}": "2000-01-01" for i in range(1, 500)} | {"NEW": "2026-09-21", "ODD": ""}
    out = I.carry_spans(base, now, "2026-12-22")
    sp = I.Spans(out)
    assert not sp("A0", "2026-12-22") and sp("A0", "2026-12-21") and sp("A1", "2026-12-22")
    assert sp("NEW", "2026-09-21") and not sp("NEW", "2026-09-18") and sp("ODD", "2026-12-22") and not sp("ODD", "2026-12-21")
    assert len(out) == len(base) + 2 and base[0][2] is None                       # 原本的不動
    assert I.carry_spans(out, now, "2026-12-29") == out                           # 沒有變動就不再加
    assert I.carry_spans(base, {}, "2026-12-22") is None                          # 沒抓到
    assert I.carry_spans(base, {f"Z{i}": "" for i in range(500)}, "2026-12-22") is None    # 一次全換＝抓錯頁


def test_ndx_falls_back_to_wikipedia_when_nasdaq_is_down(monkeypatch):
    from arm.lab import fwdfetch as F
    page = '<table id="constituents">' + "".join(f"<tr><td>{a}{b}Q</td><td>x</td></tr>" for a in "ABCDEFGHIJ" for b in "KLMNOPQRST") + "</table>"

    def nq(*a, **k):
        raise RuntimeError("timed out")

    def get(u, timeout=0, **k):
        if u == F.WIKI_NDX:
            return page.encode()
        raise RuntimeError("404")
    monkeypatch.setattr(F, "_nq_get", nq)
    monkeypatch.setattr(F, "_get", get)
    monkeypatch.setattr(F.urllib.request, "urlopen", nq)
    c = F.constituents("2026-12-22")
    assert len(c["ndx"]) == 100 and "ixic" not in c


# ── 被擋的兩個來源（2026-12-22：勞工部、證期局對 CI 固定回 403） ───────────────────────────

def _sat(n, last="2026-12-05"):
    from datetime import date, timedelta
    d = date.fromisoformat(last)
    return [(d - timedelta(days=7 * i)).isoformat() for i in range(n)][::-1]


def test_claims_due_only_after_the_normal_delay():
    from arm.lab import heatfetch_us as U
    have = {d: 1.0 for d in _sat(5)}                                                    # 最後一週 12/05
    assert not U.claims_due(have, "2026-12-24") and U.claims_due(have, "2026-12-25")     # 12/12 那一週的修正值 12/24 才公布
    assert not U.claims_due({**have, "2026-12-12": 1.0}, "2026-12-25")


def test_claims_fred_checks_overlap_and_only_fills_settled_weeks(monkeypatch):
    from datetime import date
    from arm.lab import heatfetch_us as U
    have = {d: 200000.0 for d in _sat(20)}
    new = {**{d: 200500.0 for d in _sat(12)}, "2026-12-05": 230000.0, "2026-12-12": 208581.0, "2026-12-19": 250000.0}
    got = {}
    monkeypatch.setattr(U.HD, "load", lambda k: dict(have))
    monkeypatch.setattr(U, "_merge", lambda k, src, d: got.update({k: d}) or len(d))
    monkeypatch.setattr(U, "fred", lambda s, a: dict(new))
    monkeypatch.setattr(U, "today_tw", lambda: date(2026, 12, 23))
    assert U.claims_fred() == 0 and got["us_claims"] == {}                              # 12/23：12/12 那一週還是初步數字
    monkeypatch.setattr(U, "today_tw", lambda: date(2026, 12, 25))
    assert U.claims_fred() == 1 and got["us_claims"] == {"2026-12-12": 208581.0}        # 12/19 還是初步數字，不收；已有的不蓋
    monkeypatch.setattr(U, "fred", lambda s, a: {d: v * 1.05 for d, v in new.items()})
    with pytest.raises(RuntimeError):
        U.claims_fred()


def test_fred_never_prints_the_key(monkeypatch):
    from arm.lab import heatfetch_us as U

    def boom(u, **k):
        raise RuntimeError(f"GET 失敗 {u}: 500")
    monkeypatch.setattr(U, "_get", boom)
    monkeypatch.setenv("FRED_API_KEY", "k" * 32)
    with pytest.raises(RuntimeError) as e:
        U.fred("ICNSA", "2026-01-01")
    assert "k" * 32 not in str(e.value) and e.value.__cause__ is None and e.value.__suppress_context__
    monkeypatch.delenv("FRED_API_KEY")
    with pytest.raises(RuntimeError, match="還沒設定"):
        U.fred("ICNSA", "2026-01-01")
    monkeypatch.setenv("FRED_API_KEY", "x")
    monkeypatch.setattr(U, "_get", lambda u, **k: b'{"observations":[{"date":"2026-12-12","value":"208581"},{"date":"2026-12-19","value":"."}]}')
    assert U.fred("ICNSA", "2026-01-01") == {"2026-12-12": 208581.0}


def test_sfb_manual_fills_only_missing_months_with_two_sources(tmp_path, monkeypatch):
    import json
    from arm.lab import heatfetch as H
    p = tmp_path / "sfb.json"
    p.write_text(json.dumps({"items": {"2026-11": {"v": 9.9, "src": ["a", "b"]}, "2026-12": {"v": -5.5, "src": ["a", "b"]},
                                       "2027-01": {"v": 1.0, "src": ["a"]}}}), encoding="utf-8")
    got = {}
    monkeypatch.setattr(H, "SFB_MANUAL", p)
    monkeypatch.setattr(H.HD, "load", lambda k: {"2026-11": [-82.78, 4138.14], "2026-12": [None, 4100.0]})
    monkeypatch.setattr(H, "_merge", lambda k, src, d: got.update({k: d}) or len(d))
    assert H.sfb_manual() == 1 and got["sfbflow"] == {"2026-12": [-5.5, 4100.0]}


def test_sfb_manual_file_matches_what_the_agency_published():
    import json
    from arm.lab import heatdata as HD, heatfetch as H
    have = HD.load("sfbflow")
    for ym, x in json.loads(H.SFB_MANUAL.read_text(encoding="utf-8"))["items"].items():
        assert len(x["src"]) >= 2 and all(u.startswith("https://") for u in x["src"]), ym
        if have.get(ym) and have[ym][0] is not None:
            assert x["v"] == have[ym][0], ym


def test_partial_relay_row_keeps_what_the_official_page_filled(monkeypatch):
    """轉載站只給一列的一部分（例：總資產有、財政部帳戶沒有）：不能把官方網頁補好的整列蓋成有空格。"""
    from arm.lab import heatfetch_us as U
    monkeypatch.setattr(U.HD, "load", lambda k: {"2026-12-16": [1.0, 2.0, 3.0]})
    assert U._fill_none("us_h41", {"2026-12-16": [4.0, None, None], "2026-12-23": [5.0, None, 6.0]}) == \
        {"2026-12-16": [4.0, 2.0, 3.0], "2026-12-23": [5.0, None, 6.0]}


def test_sox_weights_site_down_gives_up_after_two_tries(monkeypatch):
    """費半權重網站連不上：最多等 2 次 × 30 秒，不把美股預估（上限 300 秒）、內部人（200 秒）的時間用完。"""
    from arm.lab import fwdfetch as FF
    waits = []

    def dead(req, timeout=0, **k):
        waits.append(timeout)
        raise TimeoutError("x")
    monkeypatch.setattr(FF.urllib.request, "urlopen", dead)
    monkeypatch.setattr(FF, "_get", dead, raising=False)
    monkeypatch.setattr(FF, "_nq_get", dead)
    waits.clear()
    monkeypatch.setattr(FF, "log", lambda *a: None)
    FF.constituents("2026-12-22")
    sox = [t for t in waits if t == 30]
    assert len(sox) == 2


def test_taiwan_side_has_the_same_guard(monkeypatch, capsys):
    """台股景氣那支（fetch_heat）以前沒有時間上限：一個站卡住，後面全部沒抓、月資料的紀錄也沒存（2026-12-23）。"""
    m = _mod("fetch_heat")
    ran, saved, lim = [], [], {}
    monkeypatch.setattr(m, "today_tw", lambda: __import__("datetime").date(2026, 12, 22))
    monkeypatch.setattr(m.HD, "load", lambda k: {} if k == "_state" else {"2026-12-21": 1.0, "2026-09": 1.0})
    monkeypatch.setattr(m.HD, "save", lambda k, src, d: saved.append((k, dict(d))) or True)
    monkeypatch.setattr(m.HD, "waiting", lambda *a: False)

    def fake(name, fn, *a, limit=None, **k):
        ran.append(name)
        lim[name] = limit
        return name != "pmi"
    monkeypatch.setattr(m, "run", fake)
    m.daily()
    assert ran[-1] == "寬度與深度" and all(lim.values()) and len(ran) > 25
    assert {k for k, _ in saved} == {"_state"} and "ndc" in saved[0][1] and "pmi" not in saved[-1][1] and "mmf" in saved[-1][1]
    assert m.LIMIT_S < m.TOTAL_S < m.HARD_S < 420
    ran.clear()
    t = iter([1000.0] + [1000.0 + 370.0] * 500)
    monkeypatch.setattr(m.time, "time", lambda: next(t))
    m.daily()
    assert max(lim.values()) <= m.HARD_S - 370                                 # 快到時限才輪到的，上限跟著縮短
    ran.clear()
    monkeypatch.setattr(m, "TOTAL_S", -1)
    t = iter([1000.0] * 500)
    m.daily()
    assert ran == [] and "這一班沒抓" in capsys.readouterr().out
