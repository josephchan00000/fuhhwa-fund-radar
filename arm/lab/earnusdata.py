"""美股財報季的資料（規格 arm/lab/ernusspec.py 第 2 點；docs/lab_earnings_plan.md 第 11.2 節）。只在 CI 跑（本容器擋 Yahoo、那斯達克）。

每個美股收盤抓一次（afterhours_refresh.yml 的 scripts/fetch_earn_us.py；同一個收盤抓過就跳過，抓不到的那一家沿用舊的）：
  Yahoo quoteSummary（earnings、earningsHistory、earningsTrend、calendarEvents、incomeStatementHistoryQuarterly）
  ＋ Yahoo 季資料（fundamentals-timeseries：更早幾季的營收、淨利）＋ Yahoo 日線（近 PX_DAYS 個日曆天）
  ＋ 那斯達克財報行事曆（清單內公司公布的那幾天，每一天抓一次）。
data/lab/earn_us_raw.json：
  {"ver", "made": 台北日期, "at": 這一輪要的美股收盤日, "codes": 清單,
   "s": {代號: {"at": 抓到 Yahoo 資料時的收盤日,
               "q": {期末日: {"rt": 公布時間（美東 YYYY-MM-DDTHH:MM）, "ea": 實際 EPS, "ee": 當時預估 EPS, "rev": 營收, "ni": 淨利}}（最多 KEEP_Q 季）,
               "q0": {"end": 目前這一季期末日, "e": 預估 EPS, "en": 家數, "r": 預估營收, "rn": 家數},
               "snap": {期末日: {"e", "en", "r", "rn", "d": 記下的收盤日}}（公布前最後一版；公布時間過了就不改）,
               "ed": [下次財報日], "ede": 日期是不是估的,
               "ev": {期末日: [[日期, 收盤], ...]}（公布日前後各 EV_N 個交易日；後面湊齊就不再改）,
               "p1m": [[最近收盤日, 收盤], [PX1M 個交易日前, 收盤]], "err": 這一輪沒抓到的原因,
               "ts": {期末日: {"rev", "op", "ni"}}（Yahoo 財報口徑：總營收、營業收入、淨利，和 q 的分析師口徑分開放；規格 VER 2；
                     2026-12-24 起另有個股卡用的 eps 稀釋後 EPS、dsh 稀釋後股數、eq 股東權益、pt 稅前淨利、oi 營業利益）,
               "ty": {年度結束日: {"dsh", "eps", "ni"}}（同上，年資料：更早的股數）,
               "cik": 證監會編號（0＝查不到）, "sec_at": 上次看證監會的日期（美東）,
               "sec": {"rev": {項目: {期末日: 營收}}, "ni": {期末日: 淨利}, "ly": {項目或 "ni": {期末日: 去年同季}}}（最多 KEEP_SEC 季；每一季用自己那份財報的版本）}},
   "nq": {日期: {代號: [實際 EPS, 預估 EPS, 家數, 會計季]}}（只留清單內）, "nq_done": [抓過的日期]}
"""
from __future__ import annotations

import json
import time as _time
import urllib.parse
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from ..clock import today_tw
from . import ernusspec as S

ROOT = Path(__file__).resolve().parents[2]
RAW = ROOT / "data" / "lab" / "earn_us_raw.json"
VER = 1
MODS = "earnings,earningsHistory,earningsTrend,calendarEvents,incomeStatementHistoryQuarterly"
QS_URL = "https://query2.finance.yahoo.com/v10/finance/quoteSummary/{sym}?modules={mods}&crumb={crumb}"
TS_URL = ("https://query2.finance.yahoo.com/ws/fundamentals-timeseries/v1/finance/timeseries/{sym}"
          "?type={types}&period1={p1}&period2={p2}")
TS_KEYS = {"quarterlyTotalRevenue": "rev", "quarterlyOperatingRevenue": "op", "quarterlyNetIncome": "ni",
           # 個股卡用（docs/lab_uscard80_plan.md 第 8 節）：稀釋後 EPS、稀釋後股數、股東權益、稅前淨利、營業利益
           "quarterlyDilutedEPS": "eps", "quarterlyDilutedAverageShares": "dsh", "quarterlyStockholdersEquity": "eq",
           "quarterlyPretaxIncome": "pt", "quarterlyOperatingIncome": "oi"}
TY_KEYS = {"annualDilutedAverageShares": "dsh", "annualDilutedEPS": "eps", "annualNetIncome": "ni"}     # 年資料：更早的股數
TS_TYPES = ",".join([*TS_KEYS, *TY_KEYS])
KEEP_Q = 12            # 每家留幾季
KEEP_SEC = 14          # 證監會季報留幾季（營收年增 8 季要 12 季，多留兩季）
SEC_BUDGET_S = 90.0    # 證監會這一段最多跑多久（第一次 80 家；沒跑完的下一班接著）
SEC_WAIT = 0.15        # 每個請求隔多久（證監會上限每秒 10 次）
SEC_OLD_D = 1300       # 比最新一季早這麼多天以上的舊季不要（KEEP_SEC 季約 1,280 天）
SEC_NO_DAYS = 7        # 查不到編號、或沒有季報的（外國公司）隔幾天再看一次
TS_DAYS = 2000         # 季資料、年資料往回抓幾個日曆天（季資料 Yahoo 只給近 5 季；年資料要 4～5 年）
PX_DAYS = 150          # 日線往回抓幾個日曆天
EV_N = 3               # 公布日前後各留幾個交易日的收盤
NQ_BACK = 120          # 那斯達克只補這幾天內公布的
NQ_RETRY = 3           # 公布後幾天內，清單內公司那天還沒有實際 EPS 就再抓
BUDGET_S = 200.0
WORKERS = 4


def _ny():
    from .uscard import _ny as ny
    return ny()


def _rv(x):
    from .uscard import _rv as rv
    return rv(x)


def _dt(x):
    from .uscard import _dt as dt
    return dt(x)


def _ts_et(x) -> str | None:
    """Yahoo 的時間戳（{"raw": 秒}）→ 美東 YYYY-MM-DDTHH:MM。"""
    raw = _rv(x)
    if not raw or raw <= 0:
        return None
    return datetime.fromtimestamp(raw, _ny()).strftime("%Y-%m-%dT%H:%M")


def _r(x, n=4):
    return None if x is None else round(x, n)


# ── 解析 ─────────────────────────────────────────────────────────────────────

def parse_qs(o: dict) -> dict:
    """quoteSummary → {"q": {期末日: {...}}, "q0": {...}, "ed", "ede"}（沒有的鍵不放）。"""
    try:
        res = ((o.get("quoteSummary") or {}).get("result") or [None])[0] or {}
    except Exception:                                        # noqa: BLE001
        return {}
    q: dict[str, dict] = {}
    lab: dict[str, str] = {}                                 # earningsChart 的季別（例 3Q2026）→ 期末日
    ern = res.get("earnings") or {}
    for x in (ern.get("earningsChart") or {}).get("quarterly") or []:
        end = _dt(x.get("periodEndDate"))
        if not end:
            continue
        r = q.setdefault(end, {})
        r["rt"] = _ts_et(x.get("reportedDate"))
        r["ea"], r["ee"] = _r(_rv(x.get("actual"))), _r(_rv(x.get("estimate")))
        if x.get("date"):
            lab[str(x["date"])] = end
    for x in (res.get("earningsHistory") or {}).get("history") or []:      # earningsChart 少的季用這裡補
        end = _dt(x.get("quarter"))
        if not end:
            continue
        r = q.setdefault(end, {})
        if r.get("ea") is None:
            r["ea"] = _r(_rv(x.get("epsActual")))
        if r.get("ee") is None:
            r["ee"] = _r(_rv(x.get("epsEstimate")))
    for x in (ern.get("financialsChart") or {}).get("quarterly") or []:
        end = lab.get(str(x.get("date") or ""))
        if end:
            rev, ni = _rv(x.get("revenue")), _rv(x.get("earnings"))
            if rev:
                q[end]["rev"] = rev
            if ni is not None:
                q[end]["ni"] = ni
    for x in (res.get("incomeStatementHistoryQuarterly") or {}).get("incomeStatementHistory") or []:
        end, rev = _dt(x.get("endDate")), _rv(x.get("totalRevenue"))
        if end and rev:                                      # 其他欄位 Yahoo 現在都給 0，只拿營收
            q.setdefault(end, {}).setdefault("rev", rev)
    out: dict = {"q": {k: {kk: vv for kk, vv in v.items() if vv is not None} for k, v in q.items()}}
    for t in (res.get("earningsTrend") or {}).get("trend") or []:
        if t.get("period") != "0q" or not t.get("endDate"):
            continue
        ee, re_ = t.get("earningsEstimate") or {}, t.get("revenueEstimate") or {}
        q0 = {"end": str(t["endDate"])[:10], "e": _r(_rv(ee.get("avg"))), "en": _rv(ee.get("numberOfAnalysts")),
              "r": _rv(re_.get("avg")), "rn": _rv(re_.get("numberOfAnalysts"))}
        out["q0"] = {k: (int(v) if k in ("en", "rn") and v is not None else v) for k, v in q0.items() if v is not None}
    from .uscard import parse_cal
    out.update(parse_cal(o))
    return out


def parse_ts(o: dict) -> dict:
    """fundamentals-timeseries → {期末日: {"rev"（總營收）, "op"（營業收入）, "ni"}}（只收三個月的）。
    2026-12-23 起 Yahoo 的 quarterlyTotalRevenue 整批是空的（連年報也空），所以另外拿 quarterlyOperatingRevenue；它對有些公司不是總營收，什麼時候能用見規格第 6 點。"""
    out: dict[str, dict] = {}
    try:
        rs = ((o.get("timeseries") or {}).get("result")) or []
    except Exception:                                        # noqa: BLE001
        return {}
    for r in rs:
        k = ((r.get("meta") or {}).get("type") or [None])[0]
        key = TS_KEYS.get(k)
        if not key:
            continue
        for x in r.get(k) or []:
            if not x or x.get("periodType") not in (None, "3M"):
                continue
            v = _rv((x.get("reportedValue") or {}))
            d = str(x.get("asOfDate") or "")[:10]
            if v is not None and len(d) == 10:
                out.setdefault(d, {})[key] = v
    return out


def parse_ty(o: dict) -> dict:
    """年資料 → {年度結束日: {"dsh": 稀釋後股數, "eps", "ni"}}（個股卡：好幾種股票的公司封面沒有合計股數，過去的股數用這個）。"""
    out: dict[str, dict] = {}
    for r in ((o.get("timeseries") or {}).get("result")) or []:
        k = ((r.get("meta") or {}).get("type") or [None])[0]
        for x in r.get(k) or [] if k in TY_KEYS else []:
            v, d = _rv(((x or {}).get("reportedValue") or {})), str((x or {}).get("asOfDate") or "")[:10]
            if v is not None and len(d) == 10:
                out.setdefault(d, {})[TY_KEYS[k]] = v
    return out


def chart_q(q: dict | None) -> dict:
    """只留分析師口徑的季（有公布時間或 EPS 的）：VER 1 把財報口徑的舊季也併在 q 裡，兩種口徑混在一起。"""
    return {k: dict(v) for k, v in (q or {}).items() if any(v.get(x) is not None for x in ("rt", "ea", "ee"))}


def merge_ts(old: dict | None, new: dict | None) -> dict:
    out = {k: dict(v) for k, v in (old or {}).items()}
    for k, v in (new or {}).items():
        out.setdefault(k, {}).update(v)
    return {k: out[k] for k in sorted(out)[-KEEP_Q:]}


# ── 證監會季報（規格 VER 2、VER 4） ─────────────────────────────────────────────────────

def sec_tags() -> dict:
    return {("us-gaap", t): "USD" for t in S.SEC_REV + ("NetIncomeLoss",)}


def _own(rows: list) -> dict[str, tuple]:
    """一個項目的每一次公布 → {期末日: (那一季, 去年同季或 None)}：站在那一季自己的財報送出那天看（規格 VER 4、6）。
    自己的財報＝第一次出現那個期末日的那一份；之後只有更正版（/A）可以改它，別的財報裡的去年那一欄不算。
    第四季＝全年 − 前三季；全年的去年數字在這份年報裡重編過、前三季卻還是舊的 → 兩邊都不可靠，那一季不要。"""
    from . import ussxfeat as F
    from . import ussxspec as X
    days = lambda s, e: (date.fromisoformat(e) - date.fromisoformat(s)).days          # noqa: E731
    near = lambda e, t: abs(days(t, e)) <= S.SEC_END_D                                 # noqa: E731

    def kind(r) -> str:
        n = days(r[0], r[1])
        return next((k for k, (a, b) in (("q", X.SEC_Q_DAYS), ("9", X.SEC_9M_DAYS), ("y", X.SEC_FY_DAYS)) if a <= n <= b), r[0])

    rows = sorted((r for r in rows if r[0] and days(r[0], r[1]) >= X.SEC_Q_DAYS[0]), key=lambda r: r[3])
    first: dict[tuple, float] = {}                                                     # 同一段期間第一次寫的（起日差一兩天算同一段）
    born: dict[str, str] = {}                                                          # 期末日 → 第一次出現的公布日
    for r in rows:
        first.setdefault((kind(r), r[1]), r[2])
        born.setdefault(r[1], r[3])
    redo = lambda r: abs(r[2] - first[(kind(r), r[1])]) > S.RESTATE_TOL * abs(first[(kind(r), r[1])] or 1)      # noqa: E731
    out: dict[str, tuple] = {}
    for fd in sorted({r[3] for r in rows}):
        now = [r for r in rows if r[3] == fd]
        top = max(r[1] for r in now)
        for end in sorted({r[1] for r in now if born[r[1]] == fd or (r[1] == top and r[4].endswith("/A"))}):
            ago = (date.fromisoformat(end) - timedelta(days=365)).isoformat()
            snap = {(kind(r), r[1]): r for r in rows if r[3] <= fd and 0 <= days(r[1], end) <= 800}       # 送出那天為止，同一段期間最新的
            q = F.sec_quarters({"x": list(snap.values())}).get("x") or {}
            if end not in q:
                continue
            ly = next((v for e, (v, _) in q.items() if near(e, ago)), None)
            if ("q", end) not in snap:                                                 # 第四季是減出來的
                fy = next((r for (k, e), r in snap.items() if k == "y" and near(e, ago)), None)
                nine = next((r for (k, _), r in snap.items() if fy and k == "9" and r[0] == fy[0]), None)
                if fy and nine and redo(fy) and not redo(nine):
                    out.pop(end, None)
                    continue
            out[end] = (q[end][0], ly)
    return out


def parse_sec(doc: dict) -> dict | None:
    """companyfacts → {"rev": {項目: {期末日: 營收}}, "ni": {期末日: 淨利}, "ly": {項目或 "ni": {期末日: 去年同季}}}（單季，每一季用自己那份財報的版本）；
    營收、淨利都沒有＝None。公司換過項目名稱的（萬事達卡的淨利 2014 起改用 ProfitLoss、博通的營收 2018 起改名）會留著很久以前的舊季：
    比最新一季早 SEC_OLD_D 天以上的不要。"""
    from . import secfin as SF
    Q = {t: _own(rows) for t, rows in SF.extract(doc, "2018-01-01", tags=sec_tags(), every=True).items()}
    ends = [e for d in Q.values() for e in d]
    if not ends:
        return None
    lo = (date.fromisoformat(max(ends)) - timedelta(days=SEC_OLD_D)).isoformat()
    keep = {t: {e: d[e] for e in sorted(d)[-KEEP_SEC:] if e >= lo} for t, d in Q.items()}
    val, ly = ({t: {e: x[i] for e, x in d.items() if x[i] is not None} for t, d in keep.items()} for i in (0, 1))
    return {"rev": {t: val[t] for t in S.SEC_REV if val.get(t)}, "ni": val.get("NetIncomeLoss") or {},
            "ly": {("ni" if t == "NetIncomeLoss" else t): d for t, d in ly.items() if d}}


def sec_need(r: dict, now_et: str) -> bool:
    """這一家要不要去看證監會：沒看過、或最新公布的那一季還沒有（一天看一次）；查不到編號、沒有季報的隔 SEC_NO_DAYS 天。"""
    today, at = now_et[:10], r.get("sec_at") or ""
    if at == today:
        return False
    if at and (r.get("cik") == 0 or not r.get("sec")):
        return (date.fromisoformat(today) - date.fromisoformat(at)).days >= SEC_NO_DAYS
    if not r.get("sec") or "ly" not in r["sec"]:              # 沒有 ly＝舊格式（VER 3 以前），重抓一次
        return True
    done = [k for k, v in (r.get("q") or {}).items() if v.get("rt") and v["rt"] <= now_et]
    if not done:
        return False
    e = date.fromisoformat(max(done))
    have = [k for d in (r["sec"].get("ni") or {}, *(r["sec"].get("rev") or {}).values()) for k in d]
    return not any(abs((date.fromisoformat(k) - e).days) <= S.SEC_END_D for k in have)


def sec_update(S_: dict, now_et: str, *, email: str | None = None, budget_s: float = SEC_BUDGET_S,
               tickers=None, facts=None) -> dict:
    """要看的那幾家各抓一次 companyfacts（改 S_ 裡的 cik、sec、sec_at）。沒有設 SEC_CONTACT_EMAIL＝跳過。"""
    from . import secfin as SF
    from .ussxdata import ysym
    need = [c for c in sorted(S_) if sec_need(S_[c], now_et)]
    st = {"need": len(need), "ok": 0, "none": 0, "err": []}
    email = email or SF.contact()
    if not need or not email:
        if need:
            st["err"].append("證監會：沒有設聯絡信箱，跳過")
        return st
    t0 = _time.time()
    try:
        tick = (tickers or SF.fetch_tickers)(email)
    except Exception as e:                                   # noqa: BLE001
        st["err"].append(f"證監會代號對照：{type(e).__name__}: {str(e)[:100]}")
        return st
    for c in need:
        if _time.time() - t0 > budget_s:
            st["err"].append("證監會：時間到，下一班接著抓")
            break
        r = S_[c]
        r["cik"] = int(tick.get(ysym(c)) or 0)
        if not r["cik"]:
            r["sec_at"] = now_et[:10]
            st["none"] += 1
            continue
        try:
            x = parse_sec((facts or SF.fetch_facts)(r["cik"], email))
        except Exception as e:                               # noqa: BLE001 —— 一家抓不到只少那一家，下一班再試
            if "404" in str(e):                              # 沒有 companyfacts（剛上市、只送外國表單）
                x = None
            else:
                st["err"].append(f"證監會 {c}：{type(e).__name__}: {str(e)[:100]}")
                continue
        r["sec_at"] = now_et[:10]
        if x:
            r["sec"] = x
            st["ok"] += 1
        else:
            st["none"] += 1
        if facts is None:
            _time.sleep(SEC_WAIT)
    return st


def merge_q(old: dict, new: dict, ts: dict | None = None) -> dict:
    """舊的季＋這一輪的季（這一輪有的值蓋過舊的）＋季資料只補缺的；留最新 KEEP_Q 季。"""
    out = {k: dict(v) for k, v in (old or {}).items()}
    for k, v in (new or {}).items():
        out.setdefault(k, {}).update(v)
    for k, v in (ts or {}).items():
        r = out.setdefault(k, {})
        for kk, vv in v.items():
            r.setdefault(kk, vv)
    return {k: out[k] for k in sorted(out)[-KEEP_Q:]}


def snapshot(snap: dict, q: dict, q0: dict | None, at: str, now_et: str) -> dict:
    """規格第 5 點：目前這一季的預估每天記，那一季公布時間過了就不再改。"""
    snap = dict(snap or {})
    if not q0 or not q0.get("end") or (q0.get("e") is None and q0.get("r") is None):
        return snap
    end = q0["end"]
    rt = (q.get(end) or {}).get("rt")
    if rt and rt <= now_et:
        return snap
    snap[end] = {"e": q0.get("e"), "en": q0.get("en"), "r": q0.get("r"), "rn": q0.get("rn"), "d": at}
    return {k: snap[k] for k in sorted(snap)[-KEEP_Q:]}


def events(old: dict, q: dict, ds: list, cs: list) -> dict:
    """公布日前後的收盤（規格第 7 點用）：日線涵蓋得到、後面還沒湊齊 EV_N 天的季才重寫。"""
    ev = {k: v for k, v in (old or {}).items() if k in q}
    if not ds:
        return ev
    for end, r in q.items():
        rt = r.get("rt")
        if not rt:
            continue
        d = rt[:10]
        have = ev.get(end) or []
        if sum(1 for x in have if x[0] > d) >= EV_N:
            continue
        if d < ds[0] or d > ds[-1] and not have:
            continue
        i = next((k for k, x in enumerate(ds) if x >= d), len(ds))
        lo = max(0, i - EV_N)
        if i - lo < 1:                                       # 日線沒有公布日以前的收盤：等不到前一天，不記
            continue
        hi = min(len(ds), i + EV_N + (1 if i < len(ds) and ds[i] == d else 0))
        ev[end] = [[ds[k], round(cs[k], 4)] for k in range(lo, hi)]
    return ev


def p1m(ds: list, cs: list) -> list | None:
    if len(ds) <= S.PX1M:
        return None
    return [[ds[-1], round(cs[-1], 4)], [ds[-1 - S.PX1M], round(cs[-1 - S.PX1M], 4)]]


# ── 那斯達克 ─────────────────────────────────────────────────────────────────

def nq_need(S_: dict, nq: dict, done: list, today: str) -> list[str]:
    """要抓的那斯達克日期：清單內公司公布的那一天（美東日期）＋隔一天（NQ_DAYS），NQ_BACK 天內、還沒抓過；
    公布後 NQ_RETRY 天內那天清單內有公司還沒有實際 EPS＝再抓一次。"""
    cut = (date.fromisoformat(today) - timedelta(days=NQ_BACK)).isoformat()
    want = set()
    for c, r in S_.items():
        for end, x in (r.get("q") or {}).items():
            d = (x.get("rt") or "")[:10]
            if d and cut <= d <= today:
                want.add(d)
                d1 = (date.fromisoformat(d) + timedelta(days=S.NQ_DAYS)).isoformat()
                if d1 <= today:
                    want.add(d1)
    dn = set(done or [])
    out = []
    for d in sorted(want):
        if d not in dn:
            out.append(d)
            continue
        recent = (date.fromisoformat(today) - date.fromisoformat(d)).days <= NQ_RETRY
        if recent and any(v[0] is None for v in (nq.get(d) or {}).values()):
            out.append(d)
    return out


def nq_keep(rows: list, codes: set) -> dict:
    """那斯達克一天的列 → {代號: [實際, 預估, 家數, 會計季]}（只留清單內；代號照 Yahoo 的寫法）。"""
    out = {}
    for r in rows or []:
        sym = str(r[0]).upper().replace("/", ".")
        for k in (sym, sym.replace(".", "-")):
            if k in codes:
                out[k] = list(r[1:5])
    return out


# ── 存讀 ─────────────────────────────────────────────────────────────────────

def load(path: Path | None = None) -> dict:
    try:
        doc = json.loads((path or RAW).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return doc if doc.get("ver") == VER else {}


def save(doc: dict, path: Path | None = None) -> bool:
    """一家一行（git diff 小）；內容沒變不改寫。"""
    path = path or RAW
    head = {k: v for k, v in doc.items() if k not in ("s", "nq")}

    def block(d):
        return "{\n" + ",\n".join(json.dumps(k) + ":" + json.dumps(d[k], ensure_ascii=False, sort_keys=True, separators=(",", ":"))
                                  for k in sorted(d)) + "\n}"
    txt = (json.dumps(head, ensure_ascii=False, sort_keys=True, separators=(",", ":"))[:-1]
           + ',\n"s":' + block(doc.get("s") or {}) + ',\n"nq":' + block(doc.get("nq") or {}) + "}\n")
    if path.exists() and path.read_text(encoding="utf-8") == txt:
        return False
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(txt, encoding="utf-8")
    tmp.replace(path)
    return True


# ── 每天 ─────────────────────────────────────────────────────────────────────

def _yget(Y, url: str):
    for k in range(3):
        st, b = Y.get(url)
        if st == 429:
            _time.sleep(4 * (k + 1))
            continue
        if st == 401 and k == 0:
            Y.login()
            continue
        return st, b
    return 429, b""


def fetch_one(Y, c: str, at: str, now: datetime) -> tuple[str, dict | None, str]:
    """一家：quoteSummary＋季資料＋日線 → (代號, {"qs", "ts", "ds", "cs"}, 訊息)。"""
    from .ussxdata import fetch_since, ysym
    sym = ysym(c)
    st, b = _yget(Y, QS_URL.format(sym=urllib.parse.quote(sym), mods=MODS, crumb=urllib.parse.quote(Y.crumb or "")))
    if st == 404:
        return c, None, "Yahoo 查不到"
    if st != 200:
        return c, None, f"quoteSummary HTTP {st}"
    try:
        qs = parse_qs(json.loads(b.decode("utf-8")))
    except Exception as e:                                   # noqa: BLE001
        return c, None, f"quoteSummary 解析失敗 {type(e).__name__}"
    p2 = int(now.timestamp())
    st2, b2 = _yget(Y, TS_URL.format(sym=urllib.parse.quote(sym), types=TS_TYPES, p1=p2 - TS_DAYS * 86400, p2=p2))
    try:
        o2 = json.loads(b2.decode("utf-8")) if st2 == 200 else {}
        ts, ty = parse_ts(o2), parse_ty(o2)
    except Exception:                                        # noqa: BLE001
        ts, ty = {}, {}
    start = (now.astimezone(_ny()).date() - timedelta(days=PX_DAYS)).isoformat()
    _, s, msg = fetch_since(sym, start, timeout=20)
    ds, cs = (s or {}).get("d") or [], (s or {}).get("c") or []
    ok = [(d, x) for d, x in zip(ds, cs) if d <= at and x]
    return c, {"qs": qs, "ts": ts, "ty": ty, "ds": [d for d, _ in ok], "cs": [x for _, x in ok]}, "ok" if ok else f"日線：{msg}"


def update(codes: list[str] | None = None, *, now: datetime | None = None, force: bool = False, budget_s: float = BUDGET_S,
           Y=None, fetch=None, nq_fetch=None, sec_fetch: dict | None = None, path: Path | None = None, made: str | None = None) -> dict:
    """抓這一輪、寫 data/lab/earn_us_raw.json；回統計。fetch(Y, 代號, 收盤日, now)、nq_fetch(日期)、sec_fetch（sec_update 的參數）測試用。"""
    from .uscard import last_close
    t0 = _time.time()
    now = now or datetime.now(timezone.utc)
    if codes is None:
        from .earnus import members
        codes = sorted(members())
    want = last_close(now)
    now_et = now.astimezone(_ny()).strftime("%Y-%m-%dT%H:%M")
    old = load(path)
    stat = {"want": want, "codes": len(codes), "ok": 0, "nq": 0, "skip_n": 0, "err": []}
    S_ = {c: dict((old.get("s") or {}).get(c) or {}) for c in codes}
    need = [c for c in codes if force or S_[c].get("at") != want or "ts" not in S_[c] or "ty" not in S_[c]]      # 沒有 ts、ty＝以前的版本抓的，重抓一次
    sec_todo = [c for c in codes if sec_need(S_[c], now_et)]
    if not need and not sec_todo and old.get("at") == want and sorted(old.get("s") or {}) == sorted(codes) and not force:
        stat["skip"] = f"已經有 {want} 收盤的資料"
        return stat
    if need and Y is None:
        from .uscard import _yahoo
        Y = _yahoo()
        if Y is None:
            stat["err"].append("拿不到 Yahoo 的 crumb，這一輪不抓 Yahoo")
            need = []
    fetch = fetch or fetch_one

    def work(c):
        if _time.time() - t0 > budget_s:
            return c, "skip", None
        try:
            _, x, msg = fetch(Y, c, want, now)
        except Exception as e:                               # noqa: BLE001 —— 抓不到只少那一家
            return c, f"{type(e).__name__}: {str(e)[:120]}", None
        return c, msg, x

    with ThreadPoolExecutor(max_workers=WORKERS) as ex:
        for c, msg, x in ex.map(work, need):
            r = S_[c]
            if msg == "skip":
                stat["skip_n"] += 1
                continue
            if x is None:
                r["err"] = msg
                stat["err"].append(f"{c} {msg}")
                continue
            qs = x["qs"]
            r["q"] = merge_q(chart_q(r.get("q")), qs.get("q"))
            r["ts"] = merge_ts(r.get("ts"), x.get("ts"))
            r["ty"] = merge_ts(r.get("ty"), x.get("ty"))
            if qs.get("q0"):
                r["q0"] = qs["q0"]
            r["snap"] = snapshot(r.get("snap"), r["q"], qs.get("q0"), want, now_et)
            for k in ("ed", "ede"):
                if k in qs:
                    r[k] = qs[k]
                else:
                    r.pop(k, None)
            r["ev"] = events(r.get("ev"), r["q"], x["ds"], x["cs"])
            pm = p1m(x["ds"], x["cs"])
            if pm:
                r["p1m"] = pm
            r["at"] = want
            r.pop("err", None)
            if msg != "ok":
                r["err"] = msg
            stat["ok"] += 1
    nq, done = dict(old.get("nq") or {}), list(old.get("nq_done") or [])

    def keep_doc() -> bool:
        cut = (date.fromisoformat(want) - timedelta(days=400)).isoformat()
        return save({"ver": VER, "made": made or today_tw().isoformat(), "at": want,
                     "codes": sorted(codes), "s": {c: S_[c] for c in sorted(codes)},
                     "nq": {d: v for d, v in nq.items() if d >= cut}, "nq_done": sorted(d for d in set(done) if d >= cut)}, path)

    stat["changed"] = keep_doc()                              # 先存一次：後面兩段（證監會、那斯達克）拖到整支被砍，Yahoo 抓好的也留得住
    s2 = sec_update(S_, now_et, **({} if sec_fetch is None else sec_fetch))
    stat["sec"] = f"{s2['ok']}/{s2['need']}"
    stat["err"] += s2["err"]
    todo = nq_need(S_, nq, done, now.astimezone(_ny()).date().isoformat())
    if todo:
        if nq_fetch is None:
            from .usstk import fetch_earn_day
            nq_fetch = lambda d: fetch_earn_day(d, timeout=30, retries=1)  # noqa: E731
        cs_, bad = set(codes), 0
        for d in todo:
            if _time.time() - t0 > budget_s + 60 + (SEC_BUDGET_S if s2["need"] else 0) / 2:
                stat["err"].append("那斯達克：時間到，下一輪再補")
                break
            _, rows, msg = nq_fetch(d)
            if rows is None:
                stat["err"].append(f"那斯達克 {d}：{msg}")
                bad += "GET 失敗" in str(msg)
                if bad >= 2:                                  # 連續兩天＝網站連不上：留給下一輪（不等到整支被砍、Yahoo 抓好的也沒存）；
                    stat["err"].append("那斯達克：這一輪連不上，下一輪再補")      # 只壞一天就跳過，不擋住後面的日期
                    break
                continue
            bad = 0
            keep = nq_keep(rows, cs_)
            if keep:
                nq[d] = keep
            else:
                nq.pop(d, None)
            if d not in done:
                done.append(d)
            stat["nq"] += 1
    stat["changed"] = keep_doc() or stat["changed"]
    return stat
