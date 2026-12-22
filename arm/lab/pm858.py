"""盤前 08:58 再估（時點 C；規格 arm/lab/pmautospec.py VER 2 文末；docs/lab_premarket_plan.md 第 18.1 節）。
2026-12-21 使用者回「好」、選「另開平行步驟」：08:58:00 抓一次台指期即時價，和 08:58 的 150 檔盤前取樣同時跑、互不影響。

  點位＝前一天加權指數收盤 C＋（台指期 08:58:00 以前最後一筆成交價 − 同一口前一天 13:45 收盤）；契約選法同 pm850.pick。
  八成範圍 h＝C 自己過去日子 |誤差|/正常波動 的 P80 × 今天的正常波動（至少 C_MIN 天；不夠就不出數字）；平常差＝中位數 × 正常波動。
  過去的日子（研究檔 data/lab/pm858_research.json）：txo_data.yml 每晚算（research，要資料分支），
  日子＝main 有逐筆（data/lab/fut/tx）、5 秒指數（data/lab/fut/idx）、B（08:46 重估）也算得出來的交易日；
  08:58 只用「今天以前」的那幾天（summary 的 today）。

  research(root)                     → 研究檔（每天一列：d, o 實際 09:01, c 昨收, em, est C 的估, e2 B 的估）
  summary(rows, today)               → {n, med_em, p80_em, cover:[包住, 天數], first, last} 或 None
  estimate(pm, quotes, research, now_hms, today) → 08:58 再估 或 None
  apply(pm, e, log) / restore(pm, log) / cur(pm)   → 同 pm850（掛到 pm["e858"]、紀錄 data/lab/fut/e858.json 只留最近 KEEP 筆）
scripts/pm_0858.py 叫它（.github/workflows/fut_preopen.yml 08:58 取樣那一步的背景程序）；這裡不連網。
"""
from __future__ import annotations

import math
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
LOG = ROOT / "data" / "lab" / "fut" / "e858.json"
RES = ROOT / "data" / "lab" / "pm858_research.json"
KEEP = 120
FROM_HMS = "084500"
T_HMS = "085800"


def _f(x) -> float | None:
    try:
        v = float(x) if x not in (None, "", "-") else None
    except (TypeError, ValueError):
        return None
    return v if v and v > 0 else None


# ── 過去的日子（每晚算；只讀已存的資料）──────────────────────────────────────────────

def c_price(ticks: list[tuple], t: int | None = None) -> float | None:
    """逐筆裡 08:58:00（含）以前最後一筆成交價；08:58:00 以後的不用。"""
    from . import pmautospec as S
    t = S.C_T if t is None else t
    return next((float(p) for s, p, *_ in reversed(ticks or []) if s <= t), None)


def rows_from(days: list[str], closes: dict, ivs: dict, fday: dict, fnight: dict, load_tx, load_idx) -> list[dict]:
    """days＝有逐筆的交易日；closes＝加權指數收盤（決定前一個交易日）。純計算，測試直接餵假資料。"""
    from . import futdata as F
    from . import pmestspec as PS
    cal = sorted(closes)
    out = []
    for d in days:
        prevs = [x for x in cal if x < d]
        if not prevs or d not in closes:
            continue
        prev = prevs[-1]
        iv = ivs.get(prev)
        v = load_idx(d)
        ticks = load_tx(d) or {}
        if not iv or not v or len(v) <= PS.OPEN_T or not ticks or d not in fnight or prev not in fday or d not in fday:
            continue
        kn = max(fnight[d], key=lambda c: fnight[d][c][4])            # B（08:46 重估）的契約：夜盤成交量最大（同 pmauto.rows）
        if kn not in fday[prev] or kn not in fday[d] or not fday[d][kn][0]:
            continue
        k = F.near(d, ticks)
        px = c_price(ticks.get(k) or [])
        if k is None or px is None or k not in fday[prev] or not fday[prev][k][3]:
            continue
        c = float(closes[prev])
        out.append({"d": d, "o": round(float(v[PS.OPEN_T]), 2), "c": round(c, 2),
                    "em": round(c * iv * math.sqrt(1 / PS.TRADING_YEAR), 2),
                    "est": round(c + px - float(fday[prev][k][3]), 2), "e2": round(c + float(fday[d][kn][0]) - float(fday[prev][kn][3]), 2)})
    return out


def research(root: Path, log=print) -> dict:
    """txo_data.yml 每晚叫（root＝資料分支 checkout）：只讀最近幾個月的選擇權日行情（正常波動）與期貨日行情（前一天收盤）。"""
    from . import futdata as F
    from . import pmautospec as S
    from . import pmval as V
    from . import store
    from . import txobt as B
    days = sorted(store.dates(F.KIND_TX))
    if not days:
        return {"ver": S.VER, "spec_fp": S.fingerprint(), "rows": []}
    since = f"{int(days[0][:4]) - (days[0][5:7] == '01')}-{(int(days[0][5:7]) - 2) % 12 + 1:02d}"   # 前一個月起
    closes = B.load_close()
    bdays, book = B.load_book(root, since=since)
    m = B.Mkt(bdays, book, closes)
    cal = sorted(closes)
    need = {max((x for x in cal if x < d), default=None) for d in days}
    ivs = {d: B.straddle_iv(m, d) for d in need if d}
    fday, fnight = V.load_futday(root, since=since)
    rs = rows_from(days, closes, ivs, fday, fnight, F.load_day, F.load_idx)
    log(f"08:58 再估的日子 {len(rs)} 天（逐筆 {len(days)} 天）" + (f"，{rs[0]['d']}～{rs[-1]['d']}" if rs else ""))
    return {"ver": S.VER, "spec_fp": S.fingerprint(), "rows": rs}


def _pct(xs: list[float], q: float) -> float:
    """百分位數，線性內插（同 numpy.percentile 預設）。不用 numpy：fut_preopen.yml 那一步沒裝。"""
    v = sorted(xs)
    k = (len(v) - 1) * q / 100
    lo = math.floor(k)
    hi = min(lo + 1, len(v) - 1)
    return v[lo] + (v[hi] - v[lo]) * (k - lo)


def summary(rows: list[dict], today: str) -> dict | None:
    """只用 today 以前的日子。不到 C_MIN 天＝None（不出數字）。cover＝每一天用它以前的日子算 P80、實際有沒有包住（只列）。"""
    from . import pmautospec as S
    past = sorted((r for r in rows or [] if r.get("d", "") < today and r.get("em")), key=lambda r: r["d"])
    if len(past) < S.C_MIN:
        return None
    z = [abs(r["o"] - r["est"]) / r["em"] for r in past]
    hit = [z[i] <= _pct(z[:i], S.P80) for i in range(S.C_MIN, len(z))]
    return {"n": len(past), "first": past[0]["d"], "last": past[-1]["d"],
            "med_em": round(_pct(z, 50), 3), "p80_em": round(_pct(z, S.P80), 3),
            "cover": [sum(hit), len(hit)]}


def ok_research(research: dict | None) -> list[dict] | None:
    from . import pmautospec as S
    if not research or research.get("ver") != S.VER or not research.get("rows"):
        return None
    return research["rows"]


# ── 08:58 當下 ───────────────────────────────────────────────────────────────────

def estimate(pm: dict, quotes: list[dict], research: dict | None, now_hms: str, today: str) -> dict | None:
    """now_hms＝現在台北時間 'HHMMSS'。成交價要是今天 08:45:00～08:58:00 的那一筆（擋前一天的報價、擋 08:58 以後的成交）。"""
    from .pm850 import month_sym, pick
    rs = ok_research(research)
    st = summary(rs, today) if rs else None
    em = pm.get("em")
    if not st or not em or pm.get("next") != today or pm.get("close") is None:
        return None
    q = pick(quotes, pm)
    if not q:
        return None
    cd = str(q.get("CDate") or "")
    if cd and cd != today.replace("-", ""):
        return None
    ct = str(q.get("CTime") or "")
    px = _f(q.get("CLastPrice"))
    if not px or not re.fullmatch(r"\d{6}", ct) or not (FROM_HMS <= ct <= T_HMS) or ct > now_hms:
        return None
    sym = str(q.get("SymbolID"))
    tx = pm.get("tx") or {}
    if month_sym(tx.get("sym")) == sym[:5] and _f(tx.get("close")):
        ref, src = float(tx["close"]), "昨天 13:45 收盤"
    else:
        ref, src = _f(q.get("CRefPrice")), "期交所參考價"
    if not ref:
        return None
    from .pm850 import cur as cur850
    base = cur850(pm)
    return {"d": today, "t": f"{now_hms[:2]}:{now_hms[2:4]}:{now_hms[4:6]}", "pt": f"{ct[:2]}:{ct[2:4]}:{ct[4:6]}", "sym": sym,
            "px": px, "ref": ref, "ref_src": src, "est": round(float(pm["close"]) + px - ref),
            "typ": round(st["med_em"] * em), "p80": round(st["p80_em"] * em), "n": st["n"], "cover": st["cover"],
            "prev_est": (base or {}).get("est", pm.get("est")), "prev_t": (base or {}).get("t") or "清晨"}


_KEYS = ("t", "pt", "sym", "px", "ref", "ref_src", "est", "typ", "p80", "n", "cover", "prev_est", "prev_t")


def apply(pm: dict, e: dict, log: dict) -> bool:
    """再估是 pm 那一天的才掛上；log 只留最近 KEEP 筆。回傳有沒有掛上。"""
    if not e or e.get("d") != pm.get("next") or e.get("est") is None:
        return False
    pm["e858"] = e
    log[e["d"]] = {k: e[k] for k in _KEYS if k in e}
    for k in sorted(log)[:-KEEP]:
        del log[k]
    return True


def restore(pm: dict, log: dict) -> bool:
    """premkt.build 重算時把今天（pm["next"]）記過的 08:58 再估掛回去（同 pm850.restore：白天排程重算會整份重寫）。"""
    r = (log or {}).get(pm.get("next") or "")
    if not r or r.get("est") is None:
        return False
    pm["e858"] = {"d": pm["next"], **{k: r[k] for k in _KEYS if k in r}}
    return True


def cur(pm: dict) -> dict | None:
    """頁面要用的 08:58 再估：是這一份（next 那天）的才算。"""
    e = pm.get("e858")
    return e if e and e.get("d") == pm.get("next") and e.get("est") is not None else None
