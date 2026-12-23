#!/usr/bin/env python3
"""宇宙策略回測（規格 arm/lab/cosmospec.py，規劃 docs/lab_cosmos_plan.md）→ data/lab/cosmos_research.json。

  TZ=Asia/Taipei python3 scripts/run_cosmos.py            # 全部重算、寫檔
  TZ=Asia/Taipei python3 scripts/run_cosmos.py --print    # 只印、不寫檔
"""
from __future__ import annotations

import bisect
import itertools
import json
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from arm import clock                                     # noqa: E402
from arm.lab import cosmos as C                           # noqa: E402
from arm.lab import cosmospec as S                        # noqa: E402
from arm.lab import tilt as TL                            # noqa: E402
from arm.lab import xstrat as XT                          # noqa: E402

OUT = ROOT / "data" / "lab" / "cosmos_research.json"


def rnd(x, n=4):
    if isinstance(x, dict):
        return {k: rnd(v, n) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [rnd(v, n) for v in x]
    return round(float(x), n) if isinstance(x, (float, np.floating)) else x


def spans(U, lo):
    hi = len(U) - 1
    mid = (lo + hi) // 2
    return {"full": (lo, hi), "h1": (lo, mid), "h2": (mid, hi)}


def pack(r, ex, U, lo, sp=None):
    return {k: C.stats(r, ex, U, a, b) for k, (a, b) in (sp or spans(U, lo)).items()}


def beats(p, b):
    return p["x"] > b["x"]


def stack_plan(V, ov):
    """台股交易計畫回測那一段（candrun.tw_plan_parts）＋疊加：不留現金、留一成、留兩成。"""
    from arm.lab import candrun as R, core as CO, corespec as K, cosmoslive as L
    X = R.tw_plan_parts()
    cal, T, rf, a, b, g = X["cal"], X["T"], X["rf"], X["pa"], X["pb"], X["g"]
    nav = CO.simulate(X["tot"], rf, CO.held(X["F"]["on"]), a, b, K.COST["tw"], g * X["boom"] + (1 - g) * X["star"],
                      np.ones(T, bool), np.zeros(T), K.COST["tw_stk"], K.core_of("tw"))
    lv = np.cumprod(1 + ov)
    at = np.array([lv[bisect.bisect_right(V, d) - 1] for d in cal[a:b]])
    o = np.concatenate([[0.0], at[1:] / at[:-1] - 1])
    r = np.concatenate([[0.0], nav[1:] / nav[:-1] - 1])
    h = np.concatenate([[0.0], np.asarray(X["tot"])[a + 1:b]])
    st = lambda q: {k: v for k, v in C.stats(q, q, list(cal[a:b]), 0, b - a - 1).items() if k in ("x", "cagr", "mdd")}    # noqa: E731
    return {"a": cal[a], "b": cal[b - 1], "plan": st(r), "hold": st(h), "full": st(r + o), "corr": float(np.corrcoef(r[1:], o[1:])[0, 1]),
            **{f"res{c}": st((1 - c) * r + o) for c in L.RESERVE}}


def main() -> int:
    D = TL.load_carry()
    A = {a: C.asset(a, D) for a in S.ASSETS}
    end = min(A[a]["cal"][-1] for a in S.ASSETS)          # 四個市場都有資料的最後一天
    U = [d for d in C.union(A) if d <= end]
    lo = bisect.bisect_left(U, S.START)
    E, TOT = C.on_union(A, U, "ex"), C.on_union(A, U, "tot")
    cash = C.cash_ret(U, D)
    roll = np.array([S.ROLL[a] for a in S.ASSETS], float)
    sp = spans(U, lo)
    wt, wp = C.trend_w(A, U), C.pull_w(A, U)
    w = wt + wp
    P = C.run(w, E, cash, roll, lo)
    out = {"ver": S.VER, "spec_date": S.SPEC_DATE, "run": clock.today_tw().isoformat(), "start": U[lo], "end": U[-1], "mid": U[sp["h1"][1]],
           "main": pack(P["r"], P["ex"], U, lo), "turn_y": P["turn"] / C.stats(P["r"], P["ex"], U, lo, len(U) - 1)["yrs"]}
    # 對照
    tw, sx = S.ASSETS.index("tw"), S.ASSETS.index("spx")
    zero = lambda r: np.where(np.arange(len(r)) <= lo, 0, r)                    # noqa: E731
    B = {"B1": (zero(TOT[:, tw]), zero(E[:, tw])), "B2": (zero(TOT[:, sx]), zero(E[:, sx]))}
    f = C.run(C.fixed(w, lo), E, cash, roll, lo)
    B["B3"] = (f["r"], f["ex"])
    fl = C.run(C.trend_w(A, U, base=1.0), E, cash, roll, lo)
    B["B4"] = (fl["r"], fl["ex"])
    k4 = np.zeros_like(w)
    own = {d: i for i, d in enumerate(A["tw"]["cal"])}
    pos = np.nan_to_num(XT.pos_daily_ma(A["tw"]["px"], 200, 1))
    cur = 0.0
    for u, d in enumerate(U):
        cur = pos[own[d]] * 0.5 if d in own else cur
        k4[u, tw] = cur
    kk = C.run(k4, E, cash * 0, roll, lo)
    B["B5"] = (zero(TOT[:, tw]) + kk["ex"], zero(E[:, tw]) + kk["ex"])
    out["cmp"] = {k: pack(r, x, U, lo) for k, (r, x) in B.items()}
    for k, ww in (("trend", wt), ("pull", wp)):
        q = C.run(ww, E, cash, roll, lo)
        out["cmp"][k] = pack(q["r"], q["ex"], U, lo)
    out["avg_w"] = dict(zip(S.ASSETS, w[lo:-1].mean(0)))
    out["avg_gross"] = float(w[lo:-1].sum(1).mean())
    out["max_gross"] = float(w[lo:].sum(1).max())
    c2 = C.run(w, E, cash, roll, lo, cost=S.COST * 2)
    out["cost2"] = C.stats(c2["r"], c2["ex"], U, *sp["full"])
    e2 = C.run(w, E, cash, roll * 0, lo, cost=S.COST_ETF, fee=S.FEE_ETF)
    out["etf"] = pack(e2["r"], e2["ex"], U, lo)
    out["corr"] = np.corrcoef(E[lo + 1:].T).tolist()
    out["dial"] = {}
    for m in S.DIAL:
        q = C.run(w * m, E, cash, roll, lo)
        out["dial"][str(m)] = pack(q["r"], q["ex"], U, lo)
    # 2009 年 4 月以後（沒有大空頭的這一段）：VER 1 的弱點，另外列
    l9 = bisect.bisect_left(U, "2009-04-01")
    s9 = {"full": (l9, len(U) - 1)}
    z9 = lambda r: np.where(np.arange(len(r)) <= l9, 0, r)                      # noqa: E731
    f9 = C.run(C.fixed(w, l9), E, cash, roll, l9)
    out["since09"] = {"B1": pack(z9(TOT[:, tw]), z9(E[:, tw]), U, l9, s9)["full"], "B2": pack(z9(TOT[:, sx]), z9(E[:, sx]), U, l9, s9)["full"],
                      "B3": pack(f9["r"], f9["ex"], U, l9, s9)["full"]}
    for m in S.DIAL:
        q = C.run(w * m, E, cash, roll, l9)
        out["since09"][str(m)] = pack(q["r"], q["ex"], U, l9, s9)["full"]
    # 拿掉黃金
    B4 = {a: v for a, v in A.items() if a != "gold"}
    q = C.run(np.hstack([C.trend_w(B4, U), np.zeros((len(U), 1))]) + wp, E, cash, roll, lo)
    out["nogold"] = pack(q["r"], q["ex"], U, lo)
    # 參數鄰近
    b1 = out["cmp"]["B1"]["full"]
    grid = []
    for L, v, cap, bs in itertools.product(S.GRID["LOOKS"], S.GRID["VOL_T"], S.GRID["CAP_TREND"], S.GRID["BASE"]):
        q = C.run(C.trend_w(A, U, looks=L, vol_t=v, cap=cap, base=bs) + wp, E, cash, roll, lo)
        s = C.stats(q["r"], q["ex"], U, *sp["full"])
        grid.append({"looks": L if isinstance(L, str) else list(L), "vol": v, "cap": cap, "base": bs, "x": s["x"], "cagr": s["cagr"], "mdd": s["mdd"], "sr": s["sr"],
                     "ok": beats(s, b1) and s["mdd"] <= S.MDD_X * b1["mdd"]})
    out["grid"] = grid
    # 打亂
    rng = np.random.default_rng(20261223)
    seg, n = w[lo:], len(w) - lo
    real = out["main"]["full"]["sr"]
    srs = []
    for off in rng.integers(252, n - 252, S.SHUFFLE):
        ws = w.copy()
        ws[lo:] = np.roll(seg, off, axis=0)
        q = C.run(ws, E, cash, roll, lo)
        x = q["ex"][lo + 1:]
        srs.append(x.mean() / x.std())
    x = P["ex"][lo + 1:]
    out["shuffle"] = float(np.mean([x.mean() / x.std() > v for v in srs]))
    # 台股資料之前
    A0 = {a + "0": C.asset(a, D) for a in ("spx", "ixic", "bond")}        # 換個名字：總經策略的評估從 1990 起，這裡要從頭算拉回引擎
    U0 = [d for d in C.union(A0) if "1961-01-01" <= d <= S.EARLY[1]]
    l0 = bisect.bisect_left(U0, S.EARLY[0])
    E0, T0 = C.on_union(A0, U0, "ex"), C.on_union(A0, U0, "tot")
    c0 = C.cash_ret(U0, D, "us")
    w0 = C.trend_w(A0, U0) + C.pull_w(A0, U0, on=("spx0", "ixic0"))
    r0 = np.array([4.0, 4.0, 4.0])
    q0, f0 = C.run(w0, E0, c0, r0, l0), C.run(C.fixed(w0, l0), E0, c0, r0, l0)
    z0 = lambda r: np.where(np.arange(len(r)) <= l0, 0, r)                      # noqa: E731
    h0 = (l0, len(U0) - 1)
    out["early"] = {"main": C.stats(q0["r"], q0["ex"], U0, *h0), "fixed": C.stats(f0["r"], f0["ex"], U0, *h0),
                    "spx": C.stats(z0(T0[:, 0]), z0(E0[:, 0]), U0, *h0)}
    # 換成別的國家（J7）、拉回引擎在別的國家（J8）
    allc = {**S.FRESH, **S.FRESH2}
    try:
        X = {k: C.price_only(k) for k in allc}
    except FileNotFoundError as e:
        X = {}
        print("還沒有資料：", e)
    out["country"], out["pull_c"] = {}, {}
    for names, new in ((list(S.FRESH), False), (list(S.FRESH2), True)):
        for i, k in enumerate(names if X else []):
            trio = [names[(i + j) % len(names)] for j in range(3)]
            Z = {**{n: X[n] for n in trio}, "bond": A["bond"], "gold": A["gold"]}
            V = [d for d in C.union(Z) if d <= end]
            l1 = bisect.bisect_left(V, max(X[n]["cal"][max(S.LOOKS) + 1] for n in trio))
            e1, cz = C.on_union(Z, V, "ex"), C.cash_ret(V, D) * 0
            wz = C.trend_w(Z, V) + C.pull_w(Z, V, on=tuple(trio))
            rz = np.array([4, 4, 4, S.ROLL["bond"], S.ROLL["gold"]], float)
            g = C.run(wz, e1, cz, rz, l1)
            eq = np.where(np.arange(len(V)) <= l1, 0, e1[:, :3].mean(1))
            se = (l1, len(V) - 1)
            G, H = C.stats(g["r"], g["ex"], V, *se), C.stats(eq, eq, V, *se)
            out["country"][k] = {"new": new, "trio": trio, "a": V[l1], "main": G, "hold": H, "ok": G["sr"] > H["sr"] and G["mdd"] <= S.MDD_X * H["mdd"]}
            tr, _ = C.pull_trades(X[k]["X"])
            t = XT.trade_stats(X[k]["px"], tr, 200, S.COST)
            out["pull_c"][k] = {"new": new, **{f: t.get(f) for f in ("n", "win", "avg", "base", "base_avg", "worst", "hold")},
                                "ok": t["avg"] > 0 and t["win"] - t["base"] >= S.PULL_EDGE}
    # 疊在台股交易計畫上（STACK；只描述）
    from arm.lab import cosmoslive as L
    Z = {a: A[a] for a in S.STACK["assets"]}
    V = [d for d in C.union(Z) if d <= end]
    ez, wz = C.on_union(Z, V, "ex"), C.trend_w(Z, V, cap=S.STACK["cap"])
    ls = bisect.bisect_left(V, S.START)
    g = C.run(wz, ez, C.cash_ret(V, D) * 0, L.ROLL, ls)
    lvl = np.cumprod(1 + g["ex"][ls:])
    r63 = lvl[L.CHECK:] / lvl[:-L.CHECK] - 1
    out["stack"] = {"full": C.stats(g["ex"], g["ex"], V, ls, len(V) - 1), "avg_gross": float(wz[ls:].sum(1).mean()),
                    "d63": {"p5": float(np.percentile(r63, 5)), "p50": float(np.percentile(r63, 50)), "p95": float(np.percentile(r63, 95)), "lose": float((r63 < 0).mean())}}
    try:
        out["stack"]["plan"] = stack_plan(V, g["ex"])
    except Exception as e:                                # noqa: BLE001 —— 官方行情還沒換好時台股計畫算不出來
        print("台股計畫沒算出來，沿用上次的：", type(e).__name__, str(e)[:80])
        out["stack"]["plan"] = (((json.loads(OUT.read_text(encoding="utf-8")) if OUT.exists() else {}).get("stack")) or {}).get("plan")
    # 判定
    m, cm = out["main"], out["cmp"]
    ok = lambda s: beats(s, b1) and s["mdd"] <= S.MDD_X * b1["mdd"]             # noqa: E731
    J = {"J1": beats(m["full"], b1), "J2": all(beats(m[h], cm["B1"][h]) for h in ("h1", "h2")), "J3": m["full"]["mdd"] <= S.MDD_X * b1["mdd"],
         "J4": all(m[h]["sr"] > max(cm["B1"][h]["sr"], cm["B2"][h]["sr"]) for h in ("full", "h1", "h2")) and m["full"]["mdd"] < cm["B3"]["full"]["mdd"],
         "J5": float(np.mean([g["ok"] for g in grid])) >= S.GRID_MIN, "J6": ok(out["cost2"]),
         "J7": sum(v["ok"] for v in out["country"].values() if v["new"]) >= S.FRESH2_MIN if X else None,
         "J8": float(np.mean([v["ok"] for v in out["pull_c"].values()])) >= S.PULL_MIN if X else None, "J9": ok(out["nogold"]["full"])}
    out["judge"] = {k: (None if v is None else bool(v)) for k, v in J.items()}
    out["grid_ok"] = float(np.mean([g["ok"] for g in grid]))
    v = "可以試用" if all(J.values()) else "部分過關" if J["J1"] and J["J3"] and J["J5"] else "沒過"
    out["verdict"] = v if None not in J.values() else v + "（J7、J8 還沒有資料）"
    # 現在
    out["now"] = {"d": U[-1], "trend": dict(zip(S.ASSETS, wt[-1])), "pull": dict(zip(S.ASSETS, wp[-1])),
                  "score": {a: float(C.score(A[a]["ex"], S.LOOKS)[-1]) for a in A}, "vol": {a: float(C.ewvol(A[a]["ex"])[-1]) for a in A}}
    wk = list(range(lo, len(U), 5))
    q1 = np.cumprod(1 + P["r"][lo:]), np.cumprod(1 + B["B1"][0][lo:]), np.cumprod(1 + B["B3"][0][lo:])
    out["curve"] = {"d": [U[i] for i in wk], **{k: [round(float(z[i - lo]), 4) for i in wk] for k, z in zip(("main", "B1", "B3"), q1)}}
    out = rnd(out)
    if "--print" not in sys.argv:
        OUT.write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    show(out)
    return 0


def show(o):
    f = lambda s: (f"100萬→{s['x']*100:,.0f}萬 年化{s['cagr']:.1%} 波動{s['vol']:.1%} 風險效率{s['sr']:.2f} 最慘跌{s['mdd']:.1%}({s['mdd_d'][0]}～{s['mdd_d'][1]}) "      # noqa: E731,E501
                   f"最差一年{s['worst']:.1%} 單日{s['day']:.1%}")
    print(o["verdict"], o["judge"], f"鄰近 {o['grid_ok']:.0%}", f"打亂贏過 {o['shuffle']:.1%}")
    print(o["start"], o["mid"], o["end"], "平均部位", o["avg_w"], o["avg_gross"], "最多", o["max_gross"], "一年換手", o["turn_y"])
    for h in ("full", "h1", "h2"):
        print("──", h)
        print("  主角", f(o["main"][h]))
        for k, v in o["cmp"].items():
            print(f"  {k:5}", f(v[h]))
    print("成本加倍", f(o["cost2"])); print("ETF 版", f(o["etf"]["full"]))
    for k, v in o["early"].items():
        print("1963～1990", k, f(v))
    for m, v in o["dial"].items():
        print(f"放大 {m}", f(v["full"]), "｜後半", f(v["h2"]))
    for k, v in o["since09"].items():
        print("2009-04 起", k, f(v))
    print("沒有黃金", f(o["nogold"]["full"]))
    for k, v in o["country"].items():
        print("新" if v["new"] else "舊", k, v["trio"], v["a"], v["ok"], "\n   這套", f(v["main"]), "\n   抱著", f(v["hold"]))
    for k, v in o["pull_c"].items():
        print("拉回", "新" if v["new"] else "舊", k, v)
    print("相關", o["corr"]); print("現在", o["now"])


if __name__ == "__main__":
    raise SystemExit(main())
