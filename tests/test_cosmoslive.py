"""宇宙策略的紙上成績（arm/lab/cosmoslive.py）與隱藏頁那一塊（cosmospage.py）；docs/lab_cosmos_plan.md 第 7 節。"""
import copy
import json
from datetime import datetime
from zoneinfo import ZoneInfo

import numpy as np
import pytest

from arm.lab import cosmos as C, cosmoslive as L, cosmospage as P, cosmospec as S, tilt as TL

TP = ZoneInfo("Asia/Taipei")


@pytest.fixture(scope="module")
def assets():
    D = TL.load_carry()
    return {a: C.asset(a, D) for a in L.AS}


@pytest.fixture
def base(monkeypatch):
    monkeypatch.setattr(L, "BASE", "2026-10-02")


def test_day_by_day_same_as_one_run(assets, base):
    """一天一天記（每天只看得到那天以前的資料）和一次算完、和回測程式 run() 都要一樣。"""
    end = L.world(assets, "2026-12-18")
    one = L.new_book()
    L.update(one, end, "x", log=lambda *_: None)
    step = L.new_book()
    for d in end["U"]:
        if d >= L.BASE:
            L.update(step, L.world(assets, d), "x", log=lambda *_: None)
    assert step["days"] == one["days"] and len(one["days"]) > 50
    lo = end["U"].index(min(one["days"]))
    r = C.run(end["w"], end["E"], np.zeros(len(end["U"])), L.ROLL, lo)["ex"][lo:]
    r[0] = -end["w"][lo].sum() * S.COST                                       # 紙上成績第一天付買進成本
    assert np.allclose(r, [one["days"][d]["r"] for d in sorted(one["days"])], atol=2e-6)


def test_append_only(assets, base):
    led = L.new_book()
    L.update(led, L.world(assets, "2026-11-20"), "a", log=lambda *_: None)
    old = copy.deepcopy(led["days"])
    B = {a: {**v, "ex": v["ex"] * 1.01} for a, v in assets.items()}            # 來源事後改了數字
    new = L.update(led, L.world(B, "2026-12-01"), "b", log=lambda *_: None)
    assert new and all(led["days"][d] == v for d, v in old.items()) and all(led["days"][d]["rec"] == "b" for d in new)
    led["spec"] = 99
    assert L.update(led, L.world(assets, "2026-12-10"), "c", log=lambda *_: None) == []


def test_not_started_and_unfinished_day(assets):
    led = L.new_book()
    assert L.update(led, L.world(assets, "2026-12-22"), "x", log=lambda *_: None) == [] and L.summarize(led, {}, {}) == {"n": 0}
    assert L.last_done(datetime(2026, 12, 24, 5, 8, tzinfo=TP)) == "2026-12-22"        # 美股收了、黃金期貨還在交易
    assert L.last_done(datetime(2026, 12, 24, 18, 35, tzinfo=TP)) == "2026-12-23"


def test_friday_holiday_week_decides_on_thursday(assets):
    """聖誕節在星期五：星期四收盤就要決定（下一個交易日已經是下一週），不能等到下星期一才知道。"""
    U = ["2026-12-22", "2026-12-23", "2026-12-24"]
    assert C.week_ends(U) == [] and C.week_ends(U, "2026-12-28") == [2] and C.week_ends(U[:2], "2026-12-24") == []
    W = L.world(assets, "2026-11-25")
    assert W["next"] == "2026-11-27"


def test_plan_same_formula_as_backtest(monkeypatch):
    """上線後計畫每天的報酬：全拿的那天＝長抱 × 台股＋機動（新飆股一半、★ 0.69 其餘利息）；兩個警訊亮的那天收盤決定、
    隔天收盤換，再隔天起只剩長抱（其餘利息）；熔斷暫停也一樣。core_live 的 E 是占全部資金，換現金＝長抱那一份，不是 0。"""
    from arm.lab import core as CO, corespec as K, ks as KS
    X = C.asset("tw")
    cal = X["cal"][-6:]
    monkeypatch.setattr(L, "BASE", cal[0])
    q = {"tw_boom": (cal, [1, 1.1, 1.1, 1.21, 1.331, 1.331], []), "tw_v3l": (cal, [1, 1, 1.05, 1.05, 1.05, 1.05], [])}
    monkeypatch.setattr(KS, "live_series", lambda k, old=None: q[k])
    monkeypatch.setattr(CO, "load_live", lambda *a, **k: {"days": {cal[0]: {"tw": {"E": 1.0}}, cal[2]: {"tw": {"E": K.core_of("tw")}}}})
    p, tot = L.plan_ret(), dict(zip(X["cal"], X["tot"]))
    c = K.core_of("tw")
    assert abs(p[cal[1]] - (c * tot[cal[1]] + (1 - c) * 0.5 * 0.1)) < 1e-4
    assert abs(p[cal[2]] - (c * tot[cal[2]] + (1 - c) * 0.5 * K.STAR_ACTIVE * 0.05)) < 1e-4
    r3 = 1 + c * tot[cal[3]] + (1 - c) * 0.5 * 0.1                                         # 隔天收盤才換，這一天還是滿的；收盤換掉要扣個股成本
    assert abs(p[cal[3]] - (r3 * (1 - (1 - c) * K.COST["tw_stk"]) - 1)) < 1e-4
    assert abs(p[cal[4]] - c * tot[cal[4]]) < 1e-4 and sorted(p) == cal[1:]
    monkeypatch.setattr(CO, "load_live", lambda *a, **k: {"days": {cal[0]: {"tw": {"E": 1.0}}}})
    monkeypatch.setattr(KS, "load_live", lambda: {"slices": {"tw_boom": {"ev": [[cal[2], "pause"], [cal[2], "slow"]]}}})
    p = L.plan_ret()
    assert abs(p[cal[3]] - (r3 * (1 - (1 - c) * 0.5 * K.COST["tw_stk"]) - 1)) < 1e-4 and abs(p[cal[4]] - c * tot[cal[4]]) < 1e-4


def test_missing_book_is_not_restarted(tmp_path):
    """紀錄檔不見了＝停下，不能拿今天的資料重補一本。"""
    import importlib.util
    sp = importlib.util.spec_from_file_location("rcl", P.RES.parents[2] / "scripts" / "run_cosmoslive.py")
    m = importlib.util.module_from_spec(sp)
    sp.loader.exec_module(m)
    assert m.main(tmp_path / "x.json") == 1 and not (tmp_path / "x.json").exists()


def test_page_states():
    from arm.lab import txopage
    res = json.loads(P.RES.read_text(encoding="utf-8"))
    h = P.block({}, res, "2026-12-24")
    assert "第一筆還沒進來" in h and "沒有拿真的錢" in h and "過 8 條" in h
    s = {"asof": "2026-12-24", "n": 1, "next": "2026-12-28", "overlay": {"x": 0.004, "dd": 0.0}, "plan": {"x": -0.01, "dd": 0.01}, "plan_n": 1,
         "mix": {"0.2": {"x": -0.004, "dd": 0.004}}, "w": dict(zip(L.AS, (0.2, 0.13, 0.42, 0.14))), "goal": dict(zip(L.AS, (0.2, 0.13, 0.3, 0.14))),
         "up": {a: [True, False, True] for a in L.AS}, "in63": None, "stop": False}
    h = P.block({"sum": s}, res, "2026-12-25")
    assert "1／63 天" in h and "+0.4%" in h and "−1.0%" in h and "12/28 美股收盤要換：" in h and "42 萬換成 30 萬" in h and "1 個月、1 年" in h and "→" not in h and "資料停在" not in h
    assert "資料停在 12/24" in P.block({"sum": s}, res, "2027-01-05")
    assert "先停" in P.block({"sum": {**s, "stop": True}}, res, "2026-12-25")
    for w in ("保證獲利", "穩賺", "必賺", "一定會", "唯一", "建議買", "建議賣", "目標價", "無風險"):
        assert w not in h
    page = txopage.render()
    st = page.split('id="st"', 1)[1].split('id="calc"', 1)[0]
    assert "一份錢當兩份用" in st and page.count("一份錢當兩份用") == 1


def test_only_on_hidden_page():
    """使用者 2026-12-23：都藏在隱藏頁——別的頁面程式與推播都不能引用。"""
    lab = P.RES.parents[2] / "arm" / "lab"
    use = {p.name for p in lab.glob("*.py") if "cosmos" in p.read_text(encoding="utf-8")}
    assert use == {"cosmos.py", "cosmospec.py", "cosmoslive.py", "cosmoslivespec.py", "cosmospage.py", "txopage.py"}


def test_page_builds_without_numpy():
    """早上 08:46 重估那班只裝 certifi：沒有 numpy 也要建得出隱藏頁，而且這一塊要在。"""
    import subprocess
    import sys
    code = ("import sys; sys.modules['numpy'] = None\n"
            "from arm.lab import txopage; h = txopage.render(); assert '一份錢當兩份用' in h; print('ok')")
    r = subprocess.run([sys.executable, "-c", code], cwd=P.RES.parents[2], capture_output=True, text=True, timeout=60)
    assert r.stdout.strip() == "ok", r.stderr[-600:]
