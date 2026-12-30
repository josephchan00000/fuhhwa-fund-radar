"""06:35 開場檢查（scripts/morning_check.py）：該有的日期照台美各自的休市表算，缺哪一種就補哪一支。"""
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import morning_check as M  # noqa: E402


def _data(tw, us, nav, h):
    S = {k: {tw: 1} for k in ("inst_total", "margin_bal")} | {k: {us: 1} for k in ("sox", "tsm_adr", "vix")}
    return {"series": S}, {"funds": [{"nav_date": nav}, {"nav_date": None}]}, {"etfs": {"00991A": {"date": h}}}


def test_all_there():
    assert M.gaps(date(2026, 12, 31), *_data("2026-12-30", "2026-12-30", "2026/12/30", "2026-12-30")) == []
    assert M.gaps(date(2026, 12, 31), *_data("2026-12-30", "2026-12-30", "2026/12/29", "2026-12-30")) == []      # 淨值慢一天是正常的


def test_holidays_each_side():
    # 週一 1/4：台股上一個交易日 12/31（1/1 休市）、美股 12/31
    assert M.last_tw(date(2027, 1, 4)) == date(2026, 12, 31)
    assert M.gaps(date(2027, 1, 4), *_data("2026-12-31", "2026-12-31", "2026/12/31", "2026-12-31")) == []


def test_each_gap_goes_to_its_workflow():
    c, i, e = _data("2026-12-30", "2026-12-30", "2026/12/30", "2026-12-29")
    del c["series"]["vix"]["2026-12-30"]
    assert [w for w, _ in M.gaps(date(2026, 12, 31), c, i, e)] == [M.AH, M.EH]
    assert len(M.gaps(date(2026, 12, 31), {}, {}, {})) == 7
