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


def test_workflow_matches_script():
    y = (ROOT / ".github/workflows/clock.yml").read_text(encoding="utf-8")
    assert f"Wait timer＝{C.HOP} 分" in y and "name: clock\n" in y
    assert int(re.search(r"timeout-minutes: (\d+)", y).group(1)) >= C.HOP + 10
    for _, _, wfs in C.SLOTS:
        for w in wfs:
            assert "workflow_dispatch" in (ROOT / ".github/workflows" / w).read_text(encoding="utf-8")
