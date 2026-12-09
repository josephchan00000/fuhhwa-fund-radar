"""盤前作戰圖每天自動挑最準的版本（規格 arm/lab/pmautospec.py VER 1；docs/lab_premarket_plan.md 第 18 節）。
只讀資料分支（同 pmest），不抓任何東西。
  run(root) → data/lab/pmauto_research.json（scripts/run_pmauto.py 寫）：歷史逐日試算與判定。
  simulate(rs, stage) 是上線後每天挑版本用的同一套規則（只用當天以前已經知道結果的日子）。
"""
from __future__ import annotations

import math
from pathlib import Path

import numpy as np

from . import pmautospec as S
from . import pmestspec as PS


def rows(root: Path, log=print) -> list[dict]:
    """pmest.rows 的日子與欄位，另加當天 09:00:05 起的最高 hi、最低 lo（R1 用）。"""
    from . import heatbubble as BB
    from . import pmval as V
    idx = {d: v for d, v in V.load_idx(root).items() if d >= "2016-01-04"}
    closes = {k: float(v) for k, v in BB.taiex_daily().items() if v}
    iv = V.ivs(root)
    fday, fnight = V.load_futday(root)
    days = sorted(d for d in idx if d in closes)
    out = []
    for prev, d in zip(days[:-1], days[1:]):
        if d < PS.FIRST or d not in fnight or prev not in fday or d not in fday or not iv.get(prev):
            continue
        k = V.night_k(fnight, d)
        if k not in fday[prev] or k not in fday[d] or not fday[d][k][0]:
            continue
        v = idx[d]
        if len(v) <= PS.OPEN_T:
            continue
        c = closes[prev]
        pc = fday[prev][k][3]
        out.append({"d": d, "o": float(v[PS.OPEN_T]), "c": c, "em": c * iv[prev] * math.sqrt(1 / PS.TRADING_YEAR),
                    "e1": c + fnight[d][k][3] - pc, "e2": c + fday[d][k][0] - pc,
                    "hi": float(v[1:].max()), "lo": float(v[1:].min())})
    log(f"可用的日子 {len(out)} 天（{out[0]['d']}～{out[-1]['d']}）" if out else "沒有可用的日子")
    return out


# ── 候選 ──────────────────────────────────────────────────────────────────────

def point_cands(o: np.ndarray, c: np.ndarray, base: np.ndarray) -> dict[str, np.ndarray]:
    """{候選: 每天的估}；修偏差版前 BIAS_N 天沒有（NaN）。"""
    out = {}
    for b in S.BETAS:
        est = c + b * (base - c)
        err = o - est
        for bias in S.BIAS:
            cid = f"b{b:.1f}" + ("+" if bias else "")
            if not bias:
                out[cid] = est
                continue
            adj = np.full(len(o), np.nan)
            for i in range(S.BIAS_N, len(o)):
                adj[i] = est[i] + np.median(err[i - S.BIAS_N:i])
            out[cid] = adj
    return out


def _p80(x: np.ndarray) -> float:
    return float(np.percentile(x, S.P80))


def r0_k(o: np.ndarray, base: np.ndarray, em: np.ndarray) -> np.ndarray:
    """R0 每天的倍數（前面所有日子 β＝1 不修偏差 |e|/em 的 P80；不到 MIN_HIST 天＝NaN）。"""
    x = np.abs(o - base) / em
    k = np.full(len(o), np.nan)
    for i in range(S.MIN_HIST, len(o)):
        k[i] = _p80(x[:i])
    return k


def range_h(cid: str, i: int, em: np.ndarray, epub: np.ndarray, r0: np.ndarray, rng: np.ndarray) -> float:
    """第 i 天候選 cid 的半寬（點）；資料不夠＝NaN。epub 只用 i 以前的。"""
    if cid == "R0":
        return r0[i] * em[i]
    if cid.startswith("K"):
        return float(cid[1:]) * em[i]
    if cid.startswith("Q"):
        n = int(cid[1:])
        if i < n:
            return math.nan
        return _p80(np.abs(epub[i - n:i]) / em[i - n:i]) * em[i]
    if cid == "R1":
        if i < S.N or math.isnan(r0[i]):
            return math.nan
        lo, hi = S.R1_CLAMP
        return r0[i] * em[i] * min(max(float(np.median(rng[i - S.N:i])) / S.RANGE_NORM, lo), hi)
    raise KeyError(cid)


def iscore(h: float, e: float, em: float) -> float:
    """區間分數 ÷ em（八成範圍＝公布的點位 ± h）。"""
    return (2 * h + (2 / S.ALPHA) * max(0.0, abs(e) - h)) / em


def _pick(scores: dict[str, float], live: str) -> tuple[str, str | None]:
    """（今天用哪一版, 換版原因或 None）。分數要低 HYST 以上才換；同分不換。"""
    ok = {k: v for k, v in scores.items() if not math.isnan(v)}
    if live not in ok or not ok:
        return live, None
    best = min(ok, key=lambda k: (ok[k], k != live))
    if best != live and ok[best] <= ok[live] * (1 - S.HYST):
        return best, f"{S.name(best)} {ok[best]:.3g} 比 {S.name(live)} {ok[live]:.3g} 低 {1 - ok[best] / ok[live]:.0%}"
    return live, None


# ── 逐日挑選 ──────────────────────────────────────────────────────────────────

def simulate(rs: list[dict], stage: str, auto_point: bool = True, auto_range: bool = True) -> dict:
    """照規格逐日挑。回傳每天公布的點位、範圍、用的版本、換版紀錄，和每個候選的每天誤差／區間分數。"""
    o = np.array([r["o"] for r in rs])
    c = np.array([r["c"] for r in rs])
    em = np.array([r["em"] for r in rs])
    base = np.array([r["e1" if stage == "A" else "e2"] for r in rs])
    rng = np.array([(r["hi"] - r["lo"]) / r["em"] for r in rs])
    n = len(rs)
    P = point_cands(o, c, base)
    perr = {k: o - v for k, v in P.items()}
    r0 = r0_k(o, base, em)
    live_pt, live_rg = S.LIVE_PT, S.LIVE_RG
    est = np.zeros(n)
    epub = np.zeros(n)
    used_pt, used_rg = [], []
    H = {k: np.full(n, np.nan) for k in S.rg_ids()}
    IS = {k: np.full(n, np.nan) for k in S.rg_ids()}
    half = np.zeros(n)
    switches = []
    for i in range(n):
        if auto_point and i >= S.N:
            sc = {k: (float(np.median(np.abs(v[i - S.N:i]))) if not np.isnan(v[i - S.N:i]).any() else math.nan)
                  for k, v in perr.items()}
            new, why = _pick(sc, live_pt)
            if why:
                switches.append({"d": rs[i]["d"], "kind": "pt", "from": live_pt, "to": new, "why": why})
            live_pt = new
        est[i] = P[live_pt][i]
        epub[i] = o[i] - est[i]
        for k in S.rg_ids():
            H[k][i] = range_h(k, i, em, epub, r0, rng)
        if auto_range and i >= S.N:
            sc = {k: (float(np.mean(IS[k][i - S.N:i])) if not np.isnan(IS[k][i - S.N:i]).any() else math.nan)
                  for k in S.rg_ids()}
            new, why = _pick(sc, live_rg)
            if why:
                switches.append({"d": rs[i]["d"], "kind": "rg", "from": live_rg, "to": new, "why": why})
            live_rg = new
        for k in S.rg_ids():
            if not math.isnan(H[k][i]):
                IS[k][i] = iscore(H[k][i], epub[i], em[i])
        half[i] = H[live_rg][i]
        used_pt.append(live_pt)
        used_rg.append(live_rg)
    return {"d": [r["d"] for r in rs], "est": est, "epub": epub, "half": half, "em": em, "pt": used_pt, "rg": used_rg,
            "switches": switches, "perr": perr, "IS": IS, "H": H}


def start_index(sim: dict) -> int:
    """評估從哪一天開始：每個點位候選有 N 天誤差、每個範圍候選有 N 天分數之後。"""
    n = len(sim["d"])
    for i in range(S.N, n):
        if all(not np.isnan(v[i - S.N:i]).any() for v in sim["perr"].values()) and \
           all(not np.isnan(v[i - S.N:i]).any() for v in sim["IS"].values()):
            return i
    return n


# ── 判定 ──────────────────────────────────────────────────────────────────────

def _r(x, n=3):
    return round(float(x), n)


def _halves(ds: list[str]) -> tuple[np.ndarray, np.ndarray]:
    mid = sorted(ds)[len(ds) // 2]
    a = np.array([d < mid for d in ds])
    return a, ~a


def judge_point(sim: dict, i0: int) -> dict:
    ds = sim["d"][i0:]
    auto = np.abs(sim["epub"][i0:])
    live = np.abs(sim["perr"][S.LIVE_PT][i0:])
    h1, h2 = _halves(ds)
    out = {"n": len(ds), "first": ds[0], "last": ds[-1],
           "auto": _r(np.median(auto), 1), "live": _r(np.median(live), 1),
           "h1": [_r(np.median(auto[h1]), 1), _r(np.median(live[h1]), 1)],
           "h2": [_r(np.median(auto[h2]), 1), _r(np.median(live[h2]), 1)]}
    ok = {"full": out["auto"] < out["live"], "h1": out["h1"][0] < out["h1"][1], "h2": out["h2"][0] < out["h2"][1]}
    out["ok"], out["verdict"] = ok, ("過" if all(ok.values()) else "沒過")
    out["gain"] = _r(1 - out["auto"] / out["live"], 4) if out["live"] else 0.0
    # 只列：事後看全期最好的固定版本（用到未來）
    fx = {k: float(np.median(np.abs(v[i0:]))) for k, v in sim["perr"].items()}
    best = min(fx, key=fx.get)
    out["hindsight"] = {"id": best, "name": S.name(best), "med": _r(fx[best], 1)}
    out["share"] = _share(sim["pt"][i0:])
    out["recent"] = [_r(np.median(auto[-S.N:]), 1), _r(np.median(live[-S.N:]), 1)]
    return out


def judge_range(sim: dict, i0: int) -> dict:
    """範圍分開判：sim 是點位固定用現行版（auto_point=False）跑的，這樣只比範圍。"""
    ds = sim["d"][i0:]
    em, e = sim["em"][i0:], sim["epub"][i0:]
    ah = sim["half"][i0:]
    lh = sim["H"][S.LIVE_RG][i0:]
    a_is = np.array([iscore(h, x, m) for h, x, m in zip(ah, e, em)])
    l_is = np.array([iscore(h, x, m) for h, x, m in zip(lh, e, em)])
    h1, h2 = _halves(ds)
    out = {"n": len(ds), "first": ds[0], "last": ds[-1],
           "auto": _r(a_is.mean()), "live": _r(l_is.mean()),
           "h1": [_r(a_is[h1].mean()), _r(l_is[h1].mean())], "h2": [_r(a_is[h2].mean()), _r(l_is[h2].mean())],
           "cover": [_r((np.abs(e) <= ah).mean()), _r((np.abs(e) <= lh).mean())],
           "width_em": [_r(np.median(ah / em)), _r(np.median(lh / em))]}
    ok = {"full": out["auto"] < out["live"], "h1": out["h1"][0] < out["h1"][1], "h2": out["h2"][0] < out["h2"][1]}
    out["ok"], out["verdict"] = ok, ("過" if all(ok.values()) else "沒過")
    out["gain"] = _r(1 - out["auto"] / out["live"], 4) if out["live"] else 0.0
    fx = {k: float(np.mean([iscore(h, x, m) for h, x, m in zip(v[i0:], e, em)])) for k, v in sim["H"].items()}
    best = min(fx, key=fx.get)
    out["hindsight"] = {"id": best, "name": S.name(best), "is": _r(fx[best])}
    out["share"] = _share(sim["rg"][i0:])
    out["recent"] = {"is": [_r(a_is[-S.N:].mean()), _r(l_is[-S.N:].mean())],
                     "cover": [int((np.abs(e[-S.N:]) <= ah[-S.N:]).sum()), int((np.abs(e[-S.N:]) <= lh[-S.N:]).sum())]}
    return out


def _share(used: list[str]) -> list[list]:
    from collections import Counter
    n = len(used)
    return [[k, S.name(k), _r(v / n)] for k, v in Counter(used).most_common()]


def _per_year(sw: list[dict], kind: str, ds: list[str]) -> dict:
    yrs = sorted({d[:4] for d in ds})
    return {y: sum(1 for s in sw if s["kind"] == kind and s["d"][:4] == y and s["d"] >= ds[0]) for y in yrs}


def combo(sim: dict, live: dict, i0: int) -> dict:
    """只列：點位與範圍都自動挑 vs 都用現行（各自圍著自己公布的點位）。"""
    e, em = sim["epub"][i0:], sim["em"][i0:]
    le = live["epub"][i0:]
    a_is = np.array([iscore(h, x, m) for h, x, m in zip(sim["half"][i0:], e, em)])
    l_is = np.array([iscore(h, x, m) for h, x, m in zip(live["half"][i0:], le, em)])
    return {"med": [_r(np.median(np.abs(e)), 1), _r(np.median(np.abs(le)), 1)], "is": [_r(a_is.mean()), _r(l_is.mean())],
            "cover": [_r((np.abs(e) <= sim["half"][i0:]).mean()), _r((np.abs(le) <= live["half"][i0:]).mean())]}


def run(root: Path, log=print) -> dict:
    rs = rows(Path(root), log)
    out = {"ver": S.VER, "spec_fp": S.fingerprint(), "first": rs[0]["d"], "last": rs[-1]["d"], "n": len(rs), "stages": {}}
    for st in S.STAGES:
        pt = simulate(rs, st, auto_point=True, auto_range=False)
        rg = simulate(rs, st, auto_point=False, auto_range=True)
        both = simulate(rs, st, auto_point=True, auto_range=True)
        live = simulate(rs, st, auto_point=False, auto_range=False)
        i0 = max(start_index(pt), start_index(rg))
        ds = pt["d"][i0:]
        res = {"point": judge_point(pt, i0), "range": judge_range(rg, i0), "combo": combo(both, live, i0),
               "switch_year": {"pt": _per_year(pt["switches"], "pt", ds), "rg": _per_year(rg["switches"], "rg", ds)},
               "last_switches": [s for s in both["switches"] if s["d"] >= ds[0]][-6:],
               "today": {"pt": both["pt"][-1], "rg": both["rg"][-1]}}
        out["stages"][st] = res
        log(f"{st}：點位 自動 {res['point']['auto']} vs 現行 {res['point']['live']} → {res['point']['verdict']}；"
            f"範圍 自動 {res['range']['auto']} vs 現行 {res['range']['live']} → {res['range']['verdict']}")
    return out
