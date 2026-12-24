"""美股財報季（規格 arm/lab/ernusspec.py VER 2；docs/lab_earnings_plan.md 第 11.2 節）。只讀 repo 裡的資料、不連網。

  members()      → 清單：{代號: {"n": 名稱, "who": [[來源, 比重或 None], ...]}}（規格第 1 點；CI 抓資料也用這一份）
  season(today)  → 這一季的季底（規格第 3 點）
  company(...)   → 一家的數字（規格第 3～8 點）
  build(today)   → data/lab/earn_us.json 的內容
  write(today)   → 寫檔（內容沒變不改寫）；scripts/gen_fund_dashboard.py 建選擇權頁之前叫
資料＝data/lab/earn_us_raw.json（arm/lab/earnusdata.py，CI 抓）；頁面在 arm/lab/earnpage.py（「財報」分頁的美股）。
"""
from __future__ import annotations

import glob
import json
import statistics as st
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from . import ernusspec as S

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "data" / "lab" / "earn_us.json"
QEND = ("03-31", "06-30", "09-30", "12-31")
MON = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")


def _read(p: Path, default=None):
    try:
        return json.loads(Path(p).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def _us(t) -> str | None:
    t = str(t or "").strip().upper()
    ok = t and len(t) <= 6 and t.replace(".", "").replace("-", "").isalpha()
    return S.ALIAS.get(t, t) if ok else None


def _is_etf(nm: str, v: dict) -> bool:
    """名稱或簡介第一句（第一個「，」以前）有 ETF（簡介後面提到「旗下 iShares ETF」的資產管理公司不算）。"""
    head = str(v.get("intro") or "").split("，", 1)[0]
    return "ETF" in (nm or "").upper() or "ETF" in head.upper()


def members(root: Path = ROOT) -> dict:
    """規格第 1 點：復華基金前十大的美股＋自家 ETF 的美股持股＋美股強勢品質股；排除 ETF。"""
    out: dict[str, dict] = {}
    prof = (_read(root / "config" / "holding_profiles.json", {}) or {}).get("profiles") or {}
    etf_tk = {_us(v.get("ticker")) for nm, v in prof.items() if isinstance(v, dict) and _is_etf(nm, v)}

    def add(c, name, who, w):
        if not c or c in etf_tk:
            return
        o = out.setdefault(c, {"n": name, "who": []})
        if not o.get("n") and name:
            o["n"] = name
        for x in o["who"]:
            if x[0] == who:
                if w is not None:
                    x[1] = round((x[1] or 0) + w, 2)            # 同一檔基金拿兩種股別：比重相加
                return
        o["who"].append([who, w])
    code_of = {nm: _us(v.get("ticker")) for nm, v in prof.items()
               if isinstance(v, dict) and v.get("country") == "美國" and not _is_etf(nm, v) and _us(v.get("ticker"))}
    for p in sorted(glob.glob(str(root / "data" / "funds" / "*.json"))):
        f = _read(Path(p), {}) or {}
        who = f.get("short_name") or f.get("fund_id")
        for h in f.get("top_holdings") or []:
            add(code_of.get(h.get("name")), h.get("name"), who, h.get("weight"))
    from .. import etfwatch
    eh = (_read(root / "data" / "etf_holdings.json", {}) or {}).get("etfs") or {}
    for row in etfwatch.WATCHLIST:
        if "復華" not in row[1]:
            continue
        for h in (eh.get(row[0]) or {}).get("holdings") or []:
            s = str(h.get("stock_id") or "").strip()
            if s.upper().endswith(" US"):
                add(_us(s[:-3]), h.get("name"), row[0], h.get("weight"))
    try:
        from .. import fund_intro as FI
        from . import ussxqm as QM
        codes, names = FI.qm_codes(QM.load_live())
    except Exception:                                        # noqa: BLE001 —— 每週紀錄讀不到：少這個來源
        codes, names = [], {}
    for c in codes:
        add(_us(c), names.get(c), "美股強勢品質股", None)
    return out


# ── 季 ───────────────────────────────────────────────────────────────────────

def cq(end: str) -> str:
    """規格第 3 點：期末日往前 QMAP_DAYS 天落在的日曆季 → 那一季的季底。"""
    d = date.fromisoformat(end) - timedelta(days=S.QMAP_DAYS)
    return f"{d.year}-{QEND[(d.month - 1) // 3]}"


def season(today: str) -> str:
    d = date.fromisoformat(today) - timedelta(days=S.SEASON_LAG)
    for k in range(3, -1, -1):
        q = f"{d.year}-{QEND[k]}"
        if q <= d.isoformat():
            return q
    return f"{d.year - 1}-12-31"


# ── 一家 ─────────────────────────────────────────────────────────────────────

def _r(x, n=1):
    return None if x is None else round(x, n)


def _pc(a, b):
    return _r((a / b - 1) * 100) if a is not None and b and b > 0 else None


def beat(a, e) -> str | None:
    """規格第 4 點：hi／ok／lo；任一沒有＝None。"""
    if a is None or e is None:
        return None
    tol = max(S.FLAT_PCT * abs(e), S.FLAT_ABS)
    return "ok" if abs(a - e) <= tol + 1e-9 else "hi" if a > e else "lo"


def _sur(a, e):
    return _r((a - e) / abs(e) * 100) if a is not None and e not in (None, 0) else None


def nasdaq(nq: dict, c: str, end: str, rt: str | None) -> list | None:
    """規格第 4 點：同代號、公布日相差 NQ_DAYS 天以內、會計季的月份對得上（那斯達克沒寫會計季就不比）。"""
    if not rt:
        return None
    d0 = date.fromisoformat(rt[:10])
    fq = f"{MON[int(end[5:7]) - 1]}/{end[:4]}"
    for k in sorted(range(-S.NQ_DAYS, S.NQ_DAYS + 1), key=abs):
        x = (nq.get((d0 + timedelta(days=k)).isoformat()) or {}).get(c)
        if x and (not x[3] or x[3] == fq):
            return x
    return None


def _at(d: dict | None, end: str, tol: int = S.SEC_END_D):
    """{期末日: 值} 裡離 end 最近、差 tol 天以內的值；沒有＝None。"""
    t, best = date.fromisoformat(end), None
    for k, v in (d or {}).items():
        gap = abs((date.fromisoformat(k) - t).days)
        if v is not None and gap <= tol and (best is None or gap < best[0]):
            best = (gap, v)
    return best[1] if best else None


def _ago(end: str) -> str:
    return (date.fromisoformat(end) - timedelta(days=365)).isoformat()


def _main_q(raw: dict, key: str) -> dict:
    """分析師口徑的每一季（有公布時間或 EPS 的）。"""
    return {k: v.get(key) for k, v in (raw.get("q") or {}).items() if any(v.get(x) is not None for x in ("rt", "ea", "ee"))}


def rev_sources(raw: dict) -> list[tuple[str, dict, dict | None]]:
    """規格第 6 點：這家公司可以用的營收來源，照順序 → [(來源, {期末日: 營收}, {期末日: 去年同季}或 None＝同一份裡找一年前)]。
    一個項目、一種口徑整家一起算能不能用。"""
    q, ts, sec = _main_q(raw, "rev"), raw.get("ts") or {}, raw.get("sec") or {}
    tot, op = ({k: v[x] for k, v in ts.items() if v.get(x) is not None} for x in ("rev", "op"))

    def whole(d: dict, *refs: dict) -> bool | None:
        """不是只有一部分收入：可以對的那幾季沒有一季比每一種口徑都少 SEC_TOL 以上；沒有任何一季可以對＝None。"""
        n = 0
        for e, v in d.items():
            main = [x for r in refs if (x := _at(r, e)) is not None and x > 0]
            n += bool(main)
            if main and v < min([*main, *(x for x in (_at(op, e),) if x is not None and x > 0)]) * (1 - S.SEC_TOL):
                return False
        return True if n else None

    rev, ly = sec.get("rev") or {}, sec.get("ly") or {}
    tags = [t for t in S.SEC_REV if rev.get(t)]
    ok = {t: whole(rev[t], q, tot) for t in tags}
    known = [d for t in tags if ok[t] for d in (rev[t], {_ago(e): v for e, v in (ly.get(t) or {}).items()})]
    out = [("sec", rev[t], ly.get(t) or {}) for t in tags if (whole(rev[t], *known) if ok[t] is None else ok[t])]
    if tot:
        out.append(("yts", tot, None))
    out.append(("ych", q, None))
    r = {e: v / x for e, v in op.items() if (x := _at(q, e))}
    if r and all(abs(x - 1) <= S.OP_TOL for x in r.values()):
        mid = st.median(r.values()) if len(r) >= 3 else 1.0
        out.append(("yts", {e: v for e, v in op.items() if abs(r.get(e, mid) / mid - 1) <= S.OP_Q_TOL}, None))
    return out


def pair(raw: dict, end: str, key: str, srcs: list | None = None) -> tuple:
    """規格第 6 點：這一季和去年同季，兩邊同一個來源 → (這一季, 去年同季, 來源)；key＝rev／ni。
    來源 sec＝證監會季報、yts＝Yahoo 財報口徑、ych＝Yahoo 分析師口徑；湊不齊＝(最好的那個這一季, None, 來源)。"""
    ago = _ago(end)
    if key == "rev":
        srcs = rev_sources(raw) if srcs is None else srcs
    else:
        sec = raw.get("sec") or {}
        srcs = [("sec", sec.get("ni") or {}, (sec.get("ly") or {}).get("ni") or {}),
                ("yts", {k: v.get(key) for k, v in (raw.get("ts") or {}).items()}, None), ("ych", _main_q(raw, key), None)]
    cand = [(src, _at(d, end), _at(d, ago) if ly is None else _at(ly, end)) for src, d, ly in srcs]
    for src, a, b in cand:
        if a is not None and b is not None:
            return a, b, src
    for src, a, b in cand:
        if a is not None:
            return a, None, src
    return None, None, None


LV_TOL = {"rev": 0.02, "ni": 0.005}          # levels：另一個來源和主要來源重疊的那幾季差多少以內才能拿來補缺的那一季


def levels(raw: dict, end: str, key: str, srcs: list | None = None, n: int = 12) -> list[tuple]:
    """個股卡畫的近 n 季：[(期末日, 數字)]，整條同一個口徑——最近一季用哪個來源（pair），前面就用哪個；那個來源沒有的那一季，
    別的來源在重疊的每一季都差不多（LV_TOL）才拿來補，不然空白（LADR 兩個來源差一倍、BAC 的全年重編過）。key＝rev／ni。"""
    if key == "rev":
        srcs = rev_sources(raw) if srcs is None else srcs
    else:
        srcs = [("sec", (raw.get("sec") or {}).get("ni") or {}, ((raw.get("sec") or {}).get("ly") or {}).get("ni") or {}),
                ("yts", {k: v.get(key) for k, v in (raw.get("ts") or {}).items()}, None), ("ych", _main_q(raw, key), None)]
    a, b, src = pair(raw, end, key, srcs if key == "rev" else None)
    main = next((d for s, d, ly in srcs if s == src and _at(d, end) == a and (b is None or (_at(d, _ago(end)) if ly is None else _at(ly, end)) == b)), None)
    if a is None or main is None:
        return []
    if key == "ni" and src != "sec":                           # Yahoo 分析師口徑的淨利有時是調整後的（AVAV 2026-04 +0.63 億，財報是 −0.24 億）：財報口徑優先，
        # 另一個數字給個股卡用 EPS × 股數挑（card_q 的「另一個淨利」；AVAV 2026-01 反過來是分析師口徑對）
        yts, ych = srcs[1][1], srcs[2][1]
        return [(k, v if (v := _at(yts, k)) is not None else _at(ych, k)) for k in quarters(raw, end, n)]

    def same(s: str, d: dict, k: str) -> bool:
        r = sorted((e, v, x) for e, v in d.items() if v is not None and (x := _at(main, e)) is not None)
        if s == "sec":                                         # 同樣是季報、公司換了項目名稱（RITM）：看缺的那一季之後最近的重疊季就好
            r = [z for z in r if z[0] > k][:1]
        return bool(r) and all(abs(v - x) <= LV_TOL[key] * abs(x) for _, v, x in r)

    out = []
    for k in quarters(raw, end, n):
        vs = [v for s, d, _ in [(src, main, None), *(z for z in srcs if z[1] is not main)] if (v := _at(d, k)) is not None and (d is main or same(s, d, k))]
        p, b, _ = pair(raw, k, key, srcs if key == "rev" else None)
        out.append((k, p if b is not None and p in vs else vs[0] if vs else None))      # 算得出年增的：和年增用的同一個數字
    return out


def card_q(raw: dict, end: str, srcs: list) -> list[list]:
    """給個股卡的近 12 季（uscardpage.align；財報分頁不用）：[期末日, 營收, 營收年增 %, 淨利, 去年同季淨利, 公布日, 重編, 另一個淨利]。
    另一個淨利＝證監會沒有、Yahoo 兩種口徑又差 2% 以上的那一季，分析師口徑的那個（沒有這種情況＝None）。
    重編＝1：證監會那一條前後季都有、只少這一季＝那一年的全年在年報裡重編過、減出來的第四季不可靠（_own 不收；BAC 2025、CRWD 2026-01），
    季報摘要存的第一次公布的那個數字不能用。"""
    ni, sec = dict(levels(raw, end, "ni")), (raw.get("sec") or {}).get("ni") or {}
    lyn = ((raw.get("sec") or {}).get("ly") or {}).get("ni") or {}
    ych = _main_q(raw, "ni")
    out = []
    ks = quarters(raw, end, 12)
    for i, (k, rev) in enumerate(levels(raw, end, "rev", srcs)):
        redo = 0 < i < len(ks) - 1 and _at(sec, k) is None and _at(sec, ks[i - 1]) is not None and _at(sec, ks[i + 1]) is not None
        rt = _at({e: v.get("rt") for e, v in (raw.get("q") or {}).items()}, k)
        out.append([k, rev, rev_yoy(*pair(raw, k, "rev", srcs)[:2]), _at(ni, k), _at(lyn, k), str(rt)[:10] if rt else None, int(redo),
                    n2 if _at(sec, k) is None and (n1 := _at(ni, k)) and (n2 := _at(ych, k)) and abs(n2 / n1 - 1) > 0.02 else None])
    return out


def rev_yoy(a, b) -> float | None:
    """營收年增；任一邊 ≤ 0 不算（VER 3）。"""
    return _pc(a, b) if a is not None and b is not None and a > 0 and b > 0 else None


def quarters(raw: dict, end: str, n: int = 8) -> list[str]:
    """這一季往前 n 季的期末日（三個來源有的都算；差 SEC_END_D 天以內算同一季）。"""
    ks: list[str] = []
    sec = raw.get("sec") or {}
    for d in (raw.get("q"), raw.get("ts"), sec.get("ni"), *(sec.get("rev") or {}).values()):
        for k in d or {}:
            if k <= end and all(abs((date.fromisoformat(k) - date.fromisoformat(x)).days) > S.SEC_END_D for x in ks):
                ks.append(k)
    return sorted(ks)[-n:]


def ni_yoy(ni, ni_ly):
    """規格第 6 點：→ (百分比或 None, 字或 None)。"""
    if ni is None or ni_ly is None:
        return None, None
    if ni_ly > 0 and ni > 0:
        return _pc(ni, ni_ly), None
    if ni_ly <= 0 < ni:
        return None, "轉盈"
    if ni_ly > 0 >= ni:
        return None, "轉虧"
    return None, "虧損"


def react(ev: list, rt: str | None) -> dict | None:
    """規格第 7 點：→ {"f": 起日, "t": 迄日, "p": 百分比, "k": pre／post／mid}；要用的那一天還沒收盤＝None。"""
    if not ev or not rt:
        return None
    d, hm = rt[:10], rt[11:16]
    ds = [x[0] for x in ev]
    px = dict((x[0], x[1]) for x in ev)
    before = max((x for x in ds if x < d), default=None)
    after = min((x for x in ds if x > d), default=None)
    on = d if d in px else None
    k = "pre" if hm and hm < S.OPEN else "post" if hm and hm >= S.CLOSE else "mid"
    if k == "pre":
        f, t = before, on or after
    elif k == "post":
        f, t = on or before, after
    else:
        f, t = before, after
    if not f or not t or not px.get(f):
        return None
    return {"f": f, "t": t, "p": _r((px[t] / px[f] - 1) * 100), "k": k}


def company(c: str, raw: dict, nq: dict, sq: str, now_et: str) -> dict:
    """一家（規格第 3～8 點）。raw＝earn_us_raw.json 裡這一家。"""
    q = raw.get("q") or {}
    done = sorted(k for k, v in q.items() if v.get("rt") and v["rt"] <= now_et)
    mine = [k for k in done if cq(k) == sq]
    r: dict = {"q": sq, "ed": raw.get("ed"), "ede": raw.get("ede")}
    pm = raw.get("p1m")
    r["px1m"] = _r((pm[0][1] / pm[1][1] - 1) * 100) if pm and pm[1][1] else None
    if done:
        r["last"] = [done[-1], q[done[-1]]["rt"]]
    if not mine:
        r["in"] = False
        return r
    end = mine[-1]
    x = q[end]
    srcs = rev_sources(raw)
    rev, rev_ly, rsrc = pair(raw, end, "rev", srcs)
    ni, ni_ly, nsrc = pair(raw, end, "ni")
    r.update({"in": True, "end": end, "rt": x["rt"], "rev": rev, "ni": ni, "rev_src": rsrc, "ni_src": nsrc})
    if rev and x.get("rev") and abs(x["rev"] / rev - 1) > S.SEC_TOL:      # 分析師看的營收口徑不一樣（交易所扣掉轉付費用、平台看預訂金額…）
        r["rev_a"] = x["rev"]
    # EPS 對預估（兩家）
    ya, ye = x.get("ea"), x.get("ee")
    n = nasdaq(nq, c, end, x.get("rt"))
    na, ne = (n[0], n[1]) if n else (None, None)
    ly_, ln_ = beat(ya, ye), beat(na, ne)
    if ly_ and ln_:
        k, src = (ly_, "both") if ly_ == ln_ else ("mix", "both")
    elif ly_ or ln_:
        k, src = (ly_ or ln_), ("yahoo" if ly_ else "nasdaq")
    else:
        k, src = "na", None
    r["eps"] = {"k": k, "src": src, "y": [ya, ye, _sur(ya, ye)], "n": [na, ne, _sur(na, ne), n[2] if n else None]}
    # 營收對公布前最後一版預估（只有 Yahoo）
    sn = (raw.get("snap") or {}).get(end)
    if sn and sn.get("r") and x.get("rev"):
        p = (x["rev"] / sn["r"] - 1) * 100
        r["revb"] = {"k": "ok" if abs(p) <= S.REV_FLAT else "hi" if p > 0 else "lo", "p": _r(p), "est": sn["r"], "d": sn.get("d")}
    else:
        r["revb"] = {"k": "nosnap"}
    # 比去年同季
    r["rev_yoy"] = rev_yoy(rev, rev_ly)
    r["ni_yoy"], r["ni_txt"] = ni_yoy(ni, ni_ly)
    r["ni_ly"] = ni_ly
    r["suspect"] = bool((r["rev_yoy"] or 0) >= S.SUSPECT_REV and ni is not None and ni < 0 < (ni_ly or 0))
    r["rev8"] = [[k2, rev_yoy(*pair(raw, k2, "rev", srcs)[:2])] for k2 in quarters(raw, end)]
    r["q12"] = card_q(raw, end, srcs)
    yt = [[k2, v.get("oi"), v.get("pt"), v.get("eq")] for k2, v in sorted((raw.get("ts") or {}).items()) if k2 <= end and any(v.get(z) is not None for z in ("oi", "pt", "eq"))]
    if yt:
        r["yt"] = yt[-5:]                                      # Yahoo 財報口徑的營業利益、稅前淨利、股東權益（個股卡：證監會沒有的才用）
    nii = _at(((raw.get("sec") or {}).get("rev") or {}).get("InterestIncomeExpenseNet"), end)
    if rsrc == "sec" and nii is not None and nii == rev:        # 營收用的是淨利息收入（不動產投資信託）：個股卡要寫清楚
        r["nii"] = 1
    while len(r["rev8"]) > 1 and r["rev8"][0][1] is None:       # 剛上市的公司：前面還沒有去年同季可以比的季不列
        r["rev8"].pop(0)
    r["react"] = react((raw.get("ev") or {}).get(end), x.get("rt"))
    return r


def growth(r: dict) -> str | None:
    """規格第 6 點的成長／差不多／衰退（轉盈算成長、轉虧算衰退、兩年都虧不算）。"""
    if r.get("ni_txt") == "轉盈":
        return "up"
    if r.get("ni_txt") == "轉虧":
        return "dn"
    v = r.get("ni_yoy")
    if v is None:
        return None
    return "up" if v > S.FLAT else "dn" if v < -S.FLAT else "flat"


def summary(rows: dict, today: str) -> dict:
    """規格第 9 點。"""
    inq = [r for r in rows.values() if r.get("in")]
    ok = [r for r in inq if not r.get("suspect")]
    eps = {"hi": 0, "ok": 0, "lo": 0, "mix": 0, "na": 0}
    for r in inq:
        eps[(r.get("eps") or {}).get("k", "na")] += 1
    rv = {"hi": 0, "ok": 0, "lo": 0, "nosnap": 0}
    for r in inq:
        rv[(r.get("revb") or {}).get("k", "nosnap")] += 1
    g = {"up": 0, "flat": 0, "dn": 0, "na": 0}
    for r in ok:
        g[growth(r) or "na"] += 1
    rs = [r["react"]["p"] for r in inq if r.get("react")]
    end = (date.fromisoformat(today) + timedelta(days=S.UPCOMING_DAYS)).isoformat()
    up = []
    for c, r in rows.items():
        if r.get("in"):
            continue
        d = min((x for x in r.get("ed") or [] if x >= today), default=None)
        if d and d <= end:
            up.append([d, c, bool(r.get("ede"))])
    return {"n": len(rows), "in": len(inq), "out": len(rows) - len(inq), "eps": eps, "rev": rv, "g": g,
            "rx": {"up": sum(1 for p in rs if p > 0), "dn": sum(1 for p in rs if p < 0), "n": len(rs),
                   "med": _r(st.median(rs)) if rs else None},
            "suspect": sorted(c for c, r in rows.items() if r.get("suspect")), "upcoming": sorted(up)}


def currencies(root: Path = ROOT) -> dict[str, str]:
    """用美元以外的錢記帳的公司（Spotify＝EUR）：{代號: 幣別}。個股卡每天抓的 Yahoo 資料有寫；營收、淨利、EPS 都是那個幣別，不能標美元。"""
    out = {}
    for f in ("ussx_card.json", "ussx_card_held.json"):
        for c, s in ((_read(root / "data" / "lab" / f) or {}).get("s") or {}).items():
            k = ((s or {}).get("an") or {}).get("cur")
            if k and k != "USD":
                out[c] = k
    return out


def build(today: str, root: Path = ROOT, raw: dict | None = None, now: datetime | None = None) -> dict:
    from .corepage import us_label
    from .earnusdata import load, _ny
    M = members(root)
    raw = raw if raw is not None else load()
    now_et = (now or datetime.now(timezone.utc)).astimezone(_ny()).strftime("%Y-%m-%dT%H:%M")
    sq = season(today)
    cur = currencies(root)
    rows = {}
    for c in sorted(M):
        rw = (raw.get("s") or {}).get(c)
        if not rw or not rw.get("q"):
            rows[c] = {"q": sq, "in": False, "nodata": True}
        else:
            rows[c] = company(c, rw, raw.get("nq") or {}, sq, now_et)
        nm, what = us_label(c)
        rows[c]["n"] = nm if nm != c else (M[c].get("n") or c)
        rows[c]["ind"] = what
        rows[c]["who"] = M[c]["who"]
        if cur.get(c):
            rows[c]["cur"] = cur[c]
    return {"ver": S.VER, "fp": S.fingerprint(), "made": today, "q": sq, "at": raw.get("at"), "rows": rows, "sum": summary(rows, today)}


def write(today: str | None = None) -> bool:
    from .. import clock
    doc = build(today or clock.today_tw().isoformat())
    old = _read(OUT)
    if old and {k: v for k, v in old.items() if k != "made"} == {k: v for k, v in doc.items() if k != "made"}:
        return False
    OUT.parent.mkdir(parents=True, exist_ok=True)
    tmp = OUT.with_suffix(".tmp")
    tmp.write_text(json.dumps(doc, ensure_ascii=False, separators=(",", ":"), sort_keys=True) + "\n", encoding="utf-8")
    tmp.replace(OUT)
    return True
