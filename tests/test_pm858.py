"""盤前 08:58 再估（時點 C，pmautospec VER 2；上線 arm/lab/pm858.py＋scripts/pm_0858.py；頁面 arm/lab/premkpage.c858；
docs/lab_premarket_plan.md 第 18.1 節）。"""
import json

import numpy as np

from arm.lab import pm858 as E
from arm.lab import pmautospec as S

TODAY = "2026-12-21"
PM = {"d": "2026-12-18", "next": TODAY, "close": 38437.38, "tx": {"sym": "202701", "close": 38757}, "night": {"sym": "TXFA7-M"},
      "em": 890, "est": 39447}
Q = [{"SymbolID": "TXF-S", "CLastPrice": "", "CRefPrice": "38437.38"},
     {"SymbolID": "TXFB7-F", "CDate": "20261221", "CTime": "085755", "CLastPrice": "39600", "CRefPrice": "38800", "CTotalVolume": "40"},
     {"SymbolID": "TXFA7-F", "CDate": "20261221", "CTime": "085759", "CLastPrice": "39480", "CRefPrice": "38700", "CTotalVolume": "50000"}]


def _rows(n, start="2026-09-01", z=None):
    """n 天假的過去日子：|誤差|/em ＝ z[i]（預設 0.01～0.2 輪流）。"""
    import datetime as dt
    d0 = dt.date.fromisoformat(start)
    z = z or [0.01 * (1 + i % 20) for i in range(n)]
    return [{"d": (d0 + dt.timedelta(days=i)).isoformat(), "o": 40000 + 1000 * z[i], "c": 40000, "em": 1000, "est": 40000, "e2": 40000}
            for i in range(n)]


RES = {"ver": S.VER, "rows": _rows(30)}


def test_estimate_uses_last_trade_before_0858_and_own_history():
    e = E.estimate(PM, Q, RES, "085800", TODAY)
    st = E.summary(RES["rows"], TODAY)
    assert e["sym"] == "TXFA7-F" and e["px"] == 39480 and e["ref"] == 38757 and e["ref_src"] == "昨天 13:45 收盤"
    assert e["est"] == round(38437.38 + 39480 - 38757) and e["pt"] == "08:57:59"
    assert e["p80"] == round(st["p80_em"] * 890) and e["typ"] == round(st["med_em"] * 890) and e["n"] == 30
    assert e["prev_est"] == 39447 and e["prev_t"] == "清晨"


def test_estimate_refuses_previous_day_and_after_0858():
    assert E.estimate(PM, [dict(q, CDate="20261218") for q in Q], RES, "085800", TODAY) is None   # 前一天留在 MIS 上的報價
    assert E.estimate(PM, [dict(q, CTime="134500") for q in Q], RES, "085800", TODAY) is None     # 昨天收盤那筆
    assert E.estimate(PM, [dict(q, CTime="085801") for q in Q], RES, "085802", TODAY) is None     # 08:58:00 以後的成交不能用
    assert E.estimate(PM, [dict(q, CTime="084459") for q in Q], RES, "085800", TODAY) is None     # 08:45 以前
    assert E.estimate(PM, Q, RES, "085758", TODAY) is None                                        # 成交時間比現在晚
    assert E.estimate(PM, Q, RES, "085800", "2026-12-22") is None                                 # 盤前作戰圖不是今天的
    assert E.estimate(PM, Q, dict(RES, ver=S.VER + 1), "085800", TODAY) is None                   # 研究檔不是這一版
    assert E.estimate(PM, Q, {"ver": S.VER, "rows": _rows(S.C_MIN - 1)}, "085800", TODAY) is None  # 過去不到 C_MIN 天＝不出數字
    assert E.estimate(dict(PM, em=None), Q, RES, "085800", TODAY) is None


def test_estimate_reference_price_when_contract_rolls():
    e = E.estimate(dict(PM, tx={"sym": "202612", "close": 38000}), Q, RES, "085800", TODAY)
    assert e["ref"] == 38700 and e["ref_src"] == "期交所參考價"


def test_summary_only_uses_days_before_today():
    rows = _rows(25) + [{"d": TODAY, "o": 99999, "c": 40000, "em": 1000, "est": 40000}, {"d": "2026-12-30", "o": 0, "c": 1, "em": 1, "est": 1}]
    a = E.summary(rows, TODAY)
    b = E.summary(_rows(25), TODAY)
    assert a == b and a["n"] == 25 and a["last"] < TODAY
    z = np.array([0.01 * (1 + i % 20) for i in range(25)])
    assert a["p80_em"] == round(float(np.percentile(z, S.P80)), 3) and a["med_em"] == round(float(np.median(z)), 3)
    assert a["cover"][1] == 25 - S.C_MIN
    assert E.summary(_rows(S.C_MIN - 1), TODAY) is None
    assert E.summary(_rows(40), "2026-09-15") is None                                             # 那天以前只有 14 天


def test_c_price_and_rows_from():
    t = [(8 * 3600 + 45 * 60, 100, 2, True), (S.C_T - 1, 105, 2, False), (S.C_T, 107, 2, False), (S.C_T + 1, 999, 2, False)]
    assert E.c_price(t) == 107                                           # 08:58:00 那一筆可以、08:58:01 不行
    assert E.c_price(t[3:]) is None
    closes = {"2026-12-17": 38000.0, "2026-12-18": 38437.38, "2026-12-21": 39000.0}
    fday = {"2026-12-18": {"202701": [1, 1, 1, 38757, 9], "202612": [1, 1, 1, 38700, 1]}, "2026-12-21": {"202701": [39575, 1, 1, 1, 9]}}
    fnight = {"2026-12-21": {"202701": [1, 1, 1, 39571, 30000]}}
    ticks = {"2026-12-21": {"202702": [(S.C_T, 1, 2, False)], "202701": t}}           # 近月＝202701（futdata.near）
    idx = {"2026-12-21": [38437.38] + [39100.0] * 20}
    rs = E.rows_from(["2026-12-21"], closes, {"2026-12-18": 0.2}, fday, fnight, ticks.get, idx.get)
    assert len(rs) == 1 and rs[0]["est"] == round(38437.38 + 107 - 38757, 2) and rs[0]["e2"] == round(38437.38 + 39575 - 38757, 2)
    assert rs[0]["o"] == 39100.0 and rs[0]["em"] == round(38437.38 * 0.2 * (1 / 252) ** 0.5, 2)
    assert E.rows_from(["2026-12-21"], closes, {}, fday, fnight, ticks.get, idx.get) == []        # 沒有正常波動
    assert E.rows_from(["2026-12-21"], closes, {"2026-12-18": 0.2}, fday, {}, ticks.get, idx.get) == []   # B 算不出來的日子不算


def test_apply_restore_cur():
    log = {r["d"]: {"est": 1} for r in _rows(130, start="2026-01-01")}
    e = E.estimate(PM, Q, RES, "085800", TODAY)
    pm = dict(PM)
    assert E.apply(pm, e, log) and E.cur(pm) == e and len(log) == E.KEEP and TODAY in log
    assert not E.apply(dict(PM, next="2026-12-22"), e, {})
    new = dict(PM)                                                                    # 白天重算出來的新一份：沒有 e858
    assert E.cur(new) is None
    assert E.restore(new, log) and E.cur(new)["est"] == e["est"] and new["e858"]["p80"] == e["p80"] and new["e858"]["cover"] == e["cover"]
    assert not E.restore(dict(PM, next="2026-12-22"), log)
    assert E.cur(dict(new, next="2026-12-22")) is None                                # 過期的不用


def test_premkt_build_restores_e858():
    import inspect
    from arm.lab import premkt
    src = inspect.getsource(premkt.build)
    assert "pm858.restore(" in src and "pm850.restore(" in src


def test_page_line_only_when_e858():
    from arm.lab import premkpage as P
    assert P.c858(PM) == ""
    e = E.estimate(PM, Q, RES, "085800", TODAY)
    pm = dict(PM, e858=e)
    h = P.c858(pm)
    assert "08:58 再估" in h and f"{e['est']:,}" in h and "範圍偏窄" in h and f"資料 {e['n']} 天" in h and "→" not in h
    assert ".pz-c858{" in P.CSS and P.CSS.count(".pz-c858{") == 1


def test_fetch_gives_up_when_trade_after_0858(tmp_path, monkeypatch):
    import scripts.pm_0858 as M
    from arm.lab import premkt as PM_
    pmf, res = tmp_path / "premkt.json", tmp_path / "res.json"
    pmf.write_text(json.dumps(PM), encoding="utf-8")
    res.write_text(json.dumps(RES), encoding="utf-8")
    monkeypatch.setattr(PM_, "OUT", pmf)
    monkeypatch.setattr(E, "RES", res)
    monkeypatch.setattr(M, "skip_today", lambda: None)
    monkeypatch.setattr(M, "now_s", lambda: M.START + 0.2)
    import datetime as dt

    class C:
        @staticmethod
        def today_tw():
            return dt.date(2026, 12, 21)

        @staticmethod
        def now_tw():
            return dt.datetime(2026, 12, 21, 8, 58, 2)
    monkeypatch.setattr(M, "clock", C)
    out = tmp_path / "e.json"
    calls = []
    M.fetch(out, get_tf=lambda: (calls.append(1), ([dict(q, CTime="085801") for q in Q], "HTTP 200"))[1])
    assert not out.exists() and len(calls) == 1                                          # 晚於 08:58:00 就不再問、今天不出
    monkeypatch.setattr(C, "now_tw", staticmethod(lambda: dt.datetime(2026, 12, 21, 8, 58, 0)))
    M.fetch(out, get_tf=lambda: (Q, "HTTP 200"))
    assert json.loads(out.read_text(encoding="utf-8"))["px"] == 39480


def test_fetch_path_needs_no_numpy():
    # fut_preopen.yml 的取樣步驟只裝 certifi；2026-12-22 首次實跑就因 import numpy 掛掉
    import subprocess, sys
    code = ("import sys; sys.modules['numpy']=None; sys.modules['pandas']=None; sys.path.insert(0,'.');"
            "from arm.lab import pm858 as E;"
            "rows=[{'d':f'2026-10-{i:02d}','o':100+i,'est':100,'em':50} for i in range(1,31)];"
            "assert E.summary(rows,'2026-12-31')")
    r = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
