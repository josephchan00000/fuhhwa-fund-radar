"""宇宙策略「疊在台股計畫上」的紙上成績：怎麼記、怎麼合算。規則的正本在 arm/lab/cosmoslivespec.py。

  world(A, upto)  四個市場的日曆、漲跌、部位、最後一次決定
  update(led, W, today)  還沒記的日子記下來（只增不改）
  plan_ret()  台股交易計畫上線後每天的報酬；summarize()  頁面要的數字
scripts/run_cosmoslive.py 叫它（.github/workflows/txo_data.yml 每天）；這裡不連網。
"""
from __future__ import annotations

import bisect

import numpy as np

from . import cosmos as C
from . import cosmospec as S
from .cosmoslivespec import AS, BASE, CHECK, LIVE, LIVE_DATE, LIVE_VER, MAIN_RES, RESERVE, STOP_X, last_done  # noqa: F401

ROLL = np.array([S.ROLL[a] for a in AS], float)


def new_book() -> dict:
    return {"ver": LIVE_VER, "spec": S.VER, "date": LIVE_DATE, "base": BASE, "days": {}}


def world(A: dict, upto: str, nxt=None) -> dict:
    """四個市場都有資料的最後一天為止：日曆 U、每天的超額報酬 E、收盤後的部位 w、最後一次決定的部位 goal、下一個美股交易日。"""
    from . import xstrat as XT
    end = min(upto, *(A[a]["cal"][-1] for a in AS))
    U = [d for d in C.union({a: A[a] for a in AS}) if d <= end]
    B = {}
    for a in AS:                                          # 截到 end：比較晚才有資料的市場不能拿後面的天來決定
        k = bisect.bisect_right(A[a]["cal"], end)
        B[a] = {**A[a], "cal": A[a]["cal"][:k], "ex": A[a]["ex"][:k]}
    nx = nxt or XT.future_days("spx", U[-1], 1)[0]
    goal: list = []
    w = C.trend_w(B, U, cap=S.STACK["cap"], nxt=nx, goal=goal)
    return {"U": U, "E": C.on_union(B, U, "ex"), "w": w, "goal": goal, "next": nx,
            "up": {a: [bool(v) for v in _ups(B[a]["ex"])] for a in AS}}


def _ups(ex: np.ndarray) -> list:
    lv = np.cumsum(np.log1p(ex))
    return [lv[-1] - lv[-1 - n] > 0 for n in S.LOOKS]


def update(led: dict, W: dict, today: str, log=print) -> list[str]:
    """把還沒記的日子記下來：那天的報酬＝已經記下的前一天部位 × 那天漲跌 − 換月 − 交易成本。舊的不動。"""
    if (led.get("ver"), led.get("spec")) != (LIVE_VER, S.VER):
        log("[宇宙紙上成績] 規格版本不同，這一本不再加；要另開一本")
        return []
    U, days, new = W["U"], led.setdefault("days", {}), []
    if U[-1] < BASE:
        return []
    b = bisect.bisect_right(U, BASE) - 1
    prev = None
    for u in range(b, len(U)):
        d, now = U[u], [round(float(x), 6) for x in W["w"][u]]
        if d in days:
            prev = np.array(days[d]["w"], float)
            continue
        if u == b:
            r = -float(np.sum(now)) * S.COST
        else:
            hold = float((prev * (ROLL * 2 * S.COST)).sum()) / S.ANN
            r = float((prev * W["E"][u]).sum()) - float(np.abs(np.array(now) - prev).sum()) * S.COST - hold
        days[d] = {"w": now, "r": round(r, 8), "rec": today}
        new.append(d)
        prev = np.array(now, float)
    log(f"[宇宙紙上成績] 新記 {len(new)} 天：{'、'.join(new[-6:]) or '沒有'}（共 {len(days)} 天，資料到 {U[-1]}）")
    return new


def plan_ret() -> dict[str, float]:
    """台股交易計畫上線後每天的報酬（corespec VER 5 回測同一條式子）：長抱 × 台股含息＋機動 ×（換現金＝利息，沒有＝新飆股一半＋★ 那一半）；
    熔斷暫停中的那一份＝利息（財報驚喜代表 ★ 那一半，和回測一樣，暫停時整半算利息）。警訊、熔斷都是收盤後決定、下一個交易日收盤才換（corespec LAG），
    所以 p→d 這一天看的是 p 的前一個交易日；換的那一天扣個股成本，算法同 core.simulate。"""
    from . import core as CO, corespec as K, ks as KS, tilt as TL
    X, D = C.asset("tw"), TL.load_carry()
    old = KS.load_live()
    boom, v3 = KS.live_series("tw_boom", old), KS.live_series("tw_v3l", old)
    if not boom or not v3:
        return {}
    cal = X["cal"]
    rf = dict(zip(cal, C.cash_ret(cal, D)))
    tot = dict(zip(cal, X["tot"]))
    core, g, act = K.core_of("tw"), K.BOOM_SHARE["tw"], K.STAR_ACTIVE
    st = {d: min(max((float(v["tw"]["E"]) - core) / (1 - core), 0.0), 1.0)                            # E＝占全部資金（長抱＋機動），換成機動自己的 0～1
          for d, v in (CO.load_live().get("days") or {}).items() if "tw" in v}
    at = lambda q, d: q[1][bisect.bisect_right(q[0], d) - 1]                    # noqa: E731
    ev = {k: [e for e in (v.get("ev") or []) if e[1] in ("pause", "resume")] for k, v in (old.get("slices") or {}).items()}
    off = lambda k, q: next((e[1] for e in reversed(ev.get(k) or []) if e[0] <= q), "") == "pause"    # noqa: E731
    out, dd = {}, sorted(st)
    on = lambda x: st[dd[bisect.bisect_right(dd, x) - 1]] if dd and dd[0] <= x else 1.0               # noqa: E731
    hv = lambda x: (on(x) * g * (not off("tw_boom", x)), on(x) * (1 - g) * (not off("tw_v3l", x)))     # noqa: E731  機動裡兩份各拿著多少
    stop = min(boom[0][-1], v3[0][-1], cal[-1])
    for q, p, d in zip(cal, cal[1:], cal[2:]):
        if d <= BASE or d > stop:
            continue
        e = on(q)
        bm, sv = at(boom, d) / at(boom, p) - 1, at(v3, d) / at(v3, p) - 1
        bm, sv = rf[d] if off("tw_boom", q) else bm, rf[d] if off("tw_v3l", q) else sv
        sat = g * bm + (1 - g) * (act * sv + (1 - act) * rf[d])
        chg = sum(abs(a - b) for a, b in zip(hv(p), hv(q)))                                            # d 收盤照 p 的決定換
        out[d] = (1 + core * tot[d] + (1 - core) * (e * sat + (1 - e) * rf[d])) * (1 - (1 - core) * chg * K.COST["tw_stk"]) - 1
    return out


def _lv(r: list) -> dict:
    n = np.cumprod(1 + np.array([0.0, *r]))
    return {"x": float(n[-1] - 1), "dd": float((1 - n / np.maximum.accumulate(n)).max())}


def summarize(led: dict, W: dict, plan: dict[str, float], bt: dict | None = None) -> dict:
    """頁面要的東西（每次從整本紀錄重算）。bt＝cosmos_research.json 的 stack。"""
    ds = sorted(led["days"])
    if not ds:
        led["sum"] = {"n": 0}
        return led["sum"]
    o = {d: led["days"][d]["r"] for d in ds}
    P = {d: r for d, r in plan.items() if d <= ds[-1]}
    U = sorted({*o, *P})
    mix = {str(c): _lv([(1 - c) * P.get(d, 0.0) + o.get(d, 0.0) for d in U]) for c in RESERVE}
    ov = _lv([o[d] for d in ds])
    now = np.array(led["days"][ds[-1]]["w"], float)
    goal = np.array(W["goal"], float)
    w52 = ((bt or {}).get("d63") or {})
    led["sum"] = {"asof": ds[-1], "n": len(ds) - 1, "next": W["next"], "overlay": ov, "plan": _lv(list(P.values())) if P else None, "plan_n": len(P),
                  "mix": mix, "w": dict(zip(AS, now.round(4).tolist())), "goal": dict(zip(AS, goal.round(4).tolist())) if np.abs(goal - now).max() > 1e-6 else None,
                  "up": W["up"], "in63": (w52["p5"] <= _lv([o[d] for d in ds[:CHECK + 1]])["x"] <= w52["p95"]) if w52 and len(ds) - 1 >= CHECK else None,
                  "stop": bool(bt and ov["dd"] > STOP_X * bt["full"]["mdd"])}
    return led["sum"]
