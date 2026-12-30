"""準時鐘（scripts/ontime.py）：該觸發的班一個不漏、不重複；計時器沒設好要停下來。"""
import random
import re
import sys
from datetime import datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import ontime as C  # noqa: E402


def T(s):
    return datetime.fromisoformat(s + "+08:00")


def _walk(start, end, wait):
    """照接力跑一段時間：每一棒等 wait() 分鐘醒來；回傳 [(班的時間, 實際觸發時間, workflow)]"""
    last, now, out = start, start, []
    while now < end:
        now += timedelta(minutes=wait())
        mark, woke = last, now
        for t, wfs in C.due(last, now):
            now = max(now, t)
            out += [(t, now, w) for w in wfs]
            mark = t
        last = max(mark, woke)
    return out


def _want(start, end):
    d, out = start.date(), []
    while d <= end.date():
        for hm, days, wfs in C.SLOTS:
            t = T(f"{d}T{hm}")
            if d.isoweekday() in days and start < t < end - timedelta(hours=3):
                out += [(t, w) for w in wfs]
        d += timedelta(days=1)
    return sorted(out)


def test_two_weeks_every_slot_once_and_on_time():
    a, b = T("2026-12-28T00:03"), T("2027-01-11T00:00")
    got = _walk(a, b, lambda: 30.4)
    want = _want(a, b)
    assert sorted((t, w) for t, _, w in got if t < b - timedelta(hours=3)) == want and len(want) > 50
    assert all(real == t for t, real, _ in got)                                   # 準時：一分不差


def test_late_wake_still_fires_once():
    """計時器偶爾晚醒（最多一小時）：晚一點補觸發，不漏也不重複。"""
    rnd = random.Random(7)
    a, b = T("2026-12-28T00:03"), T("2027-01-25T00:00")
    got = _walk(a, b, lambda: 30 + rnd.choice([0, 0, 0, 5, 20, 60]))
    assert sorted((t, w) for t, _, w in got if t < b - timedelta(hours=3)) == _want(a, b)
    assert max((real - t) for t, real, _ in got) <= timedelta(minutes=62)


def test_morning_refresh_waits_for_vix_close():
    """VIX 收在紐約 16:15（冬天＝台北 05:15）、Yahoo 延遲 15 分鐘；06:35 晨報前要跑完（一輪約 16 分鐘）。"""
    hm = [h for h, _, w in C.SLOTS if h < "07:00" and "afterhours_refresh.yml" in w]
    assert len(hm) == 1 and "05:30" <= hm[0] <= "06:10"


def test_too_old_slots_are_skipped():
    assert C.due(T("2026-12-28T00:00"), T("2026-12-28T13:00")) == []               # 07:52 已過 5 小時 → 不補
    assert [t.strftime("%H:%M") for t, _ in C.due(T("2026-12-28T00:00"), T("2026-12-28T09:30"))] == ["07:52"]
    assert C.due(T("2026-12-26T00:00"), T("2026-12-26T15:20")) == []               # 週六不跑


def test_stops_when_timer_is_not_set(monkeypatch, capsys):
    fired = []
    monkeypatch.setattr(C, "fire", lambda *a: fired.append(a) or True)
    monkeypatch.setattr(C, "waited_min", lambda: 0.3)
    assert C.tick("") == 1 and fired == [] and "等待計時器" in capsys.readouterr().out


def test_next_leg_is_called_with_the_mark(monkeypatch):
    fired = []
    monkeypatch.setattr(C, "fire", lambda *a: fired.append(a) or True)
    monkeypatch.setattr(C, "waited_min", lambda: 30.2)
    monkeypatch.setattr(C, "due", lambda *a, **k: [])
    assert C.tick("") == 0 and len(fired) == 1 and fired[0][0] == "clock.yml" and fired[0][2].startswith("inputs[last]=20")


def test_recheck_slots_follow_each_afterhours_run():
    """四個 Routine 停用後沒有人在班後回頭看：下午、晚上各多跑一次，缺了才會真的抓（早退條件在 check_afterhours_fresh）。"""
    hm = [int(h[:2]) * 60 + int(h[3:]) for h, _, w in C.SLOTS if "afterhours_refresh.yml" in w and h > "12:00"]
    assert len(hm) == 4 and hm == sorted(hm)
    assert hm[1] - hm[0] >= 40 and hm[1] < 18 * 60 and hm[3] - hm[2] >= 40 and hm[3] >= 22 * 60 + 45
    al = sorted(int(h[:2]) * 60 + int(h[3:]) for h, _, _ in C.SLOTS)
    assert min(b - a for a, b in zip(al, al[1:])) >= C.HOP + 3                   # 太近的話後面那班會晚


def test_recheck_fires_only_when_something_is_missing(monkeypatch, capsys):
    """2026-12-30 22:50 第一次實跑：資料都到了還是空跑 6 分鐘、多部署一次 → 先看 main，都有就不觸發。"""
    assert C.RECHECK <= {h for h, _, _ in C.SLOTS}
    for hm, need in (("22:50", False), ("22:50", True), ("21:47", False)):
        fired = []
        monkeypatch.setattr(C, "fire", lambda *a: fired.append(a[0]) or True)
        monkeypatch.setattr(C, "waited_min", lambda: 30.2)
        monkeypatch.setattr(C, "due", lambda *a, **k: [(T(f"2026-12-30T{hm}"), ("afterhours_refresh.yml",))])
        monkeypatch.setattr(C, "missing", lambda now: ["當日融資融券餘額"] if need else [])
        assert C.tick("") == 0
        assert fired == (["clock.yml"] if hm in C.RECHECK and not need else ["afterhours_refresh.yml", "clock.yml"])


def test_missing_uses_the_watchdog_rules(monkeypatch):
    import json
    docs = {"macro_chips": {"series": {"inst_total": {"2026-12-30": 1}, "margin_bal": {"2026-12-29": 1}}}, "_index": {"funds": [{"nav_date": "2026/12/29"}]}}
    monkeypatch.setenv("GITHUB_REPOSITORY", "a/b")
    monkeypatch.setattr(C, "_api", lambda *a: json.dumps(docs[a[-1].rsplit("/", 1)[1][:-5]]))
    assert C.missing(T("2026-12-30T16:31")) == [] and C.missing(T("2026-12-30T22:50")) == ["當日融資融券餘額"]
    assert len(C.missing(T("2026-12-31T16:31"))) == 1 and C.missing(T("2027-01-01T22:50")) == []      # 1/1 台股休市
    monkeypatch.setattr(C, "_api", lambda *a: "not json")
    assert C.missing(T("2026-12-30T22:50"))[0].startswith("檢查不了")                                  # 讀不到 → 照樣觸發


def test_clock_checks_out_what_recheck_needs():
    y = (ROOT / ".github/workflows/clock.yml").read_text(encoding="utf-8")
    tick = y.split("  revive:")[0]
    files = re.search(r"sparse-checkout: \|.*\n((?: {12}\S+\n)+)", tick).group(1).split()
    assert "scripts/ontime.py" in files and all((ROOT / f).exists() for f in files)
    import shutil, subprocess, tempfile                                                             # 只有這幾個檔也要跑得動
    with tempfile.TemporaryDirectory() as d:
        for f in files:
            (Path(d) / f).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(ROOT / f, Path(d) / f)
        r = subprocess.run([sys.executable, "-c", "import sys; sys.path.insert(0,'scripts'); import check_afterhours_fresh as a, datetime as D; print(a.is_trading_day(D.date(2026,12,30),None), a.is_trading_day(D.date(2027,1,1),None))"], cwd=d, capture_output=True, text=True)
    assert r.stdout.split() == ["True", "False"], r.stderr


def _revive(monkeypatch, seen):
    fired, seq = [], iter(seen)
    monkeypatch.setattr(C, "running", lambda wf: next(seq))
    monkeypatch.setattr(C, "fire", lambda *a: fired.append(a) or True)
    monkeypatch.setattr(C.time, "sleep", lambda s: None)
    assert C.revive() == 0
    return fired


def test_revive_looks_twice_and_covers_the_gap(monkeypatch):
    assert _revive(monkeypatch, [1]) == [] and _revive(monkeypatch, [0, 1]) == []       # 交棒那一兩秒看不到人 → 再看一次
    f = _revive(monkeypatch, [0, 0])
    assert len(f) == 1 and f[0][0] == "clock.yml"
    last = datetime.fromisoformat(f[0][2].split("=", 1)[1])
    woke = datetime.now(C.TW) + timedelta(minutes=C.HOP)
    assert timedelta(minutes=C.LATE - 1) < woke - last < timedelta(minutes=C.LATE + 1)  # 錯過的班補得回來


def test_watched_workflow_names_exist():
    y = (ROOT / ".github/workflows/clock.yml").read_text(encoding="utf-8")
    want = re.findall(r"'([^']+)'", re.search(r"workflows: \[(.+)\]", y).group(1))
    have = {re.search(r"^name: (.+)$", p.read_text(encoding="utf-8"), re.M).group(1).strip() for p in (ROOT / ".github/workflows").glob("*.yml")}
    assert len(want) == 4 and set(want) <= have


def test_workflow_matches_script():
    y = (ROOT / ".github/workflows/clock.yml").read_text(encoding="utf-8")
    assert f"Wait timer＝{C.HOP} 分" in y and "name: clock\n" in y
    assert int(re.search(r"timeout-minutes: (\d+)", y).group(1)) >= C.HOP + 10
    for _, _, wfs in C.SLOTS:
        for w in wfs:
            assert "workflow_dispatch" in (ROOT / ".github/workflows" / w).read_text(encoding="utf-8")
