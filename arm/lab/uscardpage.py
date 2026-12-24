"""美股個股卡（配置頁 v2 第 4 步；docs/lab_cfg_v2_plan.md 第 3.3 節）：配置頁美股列的股票（手上的、要買的、名單前 5 名裡
手上沒有的）點了打開的卡片——策略、重點、走勢、為什麼選它（＋飆股體質檢查）、成長、獲利、估值、同產業、籌碼、分析師、公司
（和台股個股卡同一組頁籤、同一個順序；docs/lab_stock_page_plan.md 第 4.1 節）。
走勢可切 6 個月／1 年／3 年／5 年、有成交量與 52 週高點；成長、獲利、估值是 2026-10-28 補的（docs/lab_review_plan.md 第 4 節 (a)(b)(c)）：
SEC 季報（usfin.py，每週六）配上每天的股價，本益比、淨值比和自己過去 5 年比。

資料：每週紀錄（ussx_qm_live.json：持股、名單、met／met0＝五個條件）＋每天的 50 日線檢查（ussx_qm_watch.json）＋
每天的卡片資料（ussx_card.json：近一年收盤與 50 日線、Yahoo 分析師預估、財報日；uscard.py）＋簡介庫。
配置、為什麼選它、公司三段在這裡組好（持股、比重、賣出日都用 cfgpage.us_state 的結果，和配置頁那一列一致）；
走勢、分析師兩段由瀏覽器畫（JS 函式一律 uc 開頭；「目標價」只准出現在 ucAn，引述分析師的數字、附 Yahoo 的來源連結，
同台股公司卡「法人預估」的例外，tests/test_uscardpage.py 守）。
頁面資料：D.cfg.us.uc＝{"o": [代號（配置頁的順序）], "cal": [近一年交易日], "d": 卡片資料要的美股收盤日, "s": {代號: {...}}}。
網址 #us=代號。
"""
from __future__ import annotations

import html
import math
import re

from datetime import date, timedelta

from .. import fund_intro as FI
from ..clock import today_tw
from . import corepage as CPG
from . import earnus as EU
from . import usfin as UF
from . import ussxspec as QX
from . import uszh as ZH

YF = "https://finance.yahoo.com/quote/"
SEC = "https://www.sec.gov/cgi-bin/browse-edgar?action=getcompany&owner=include&count=40&CIK="


def _e(x) -> str:
    return html.escape(str(x if x is not None else ""))


def ysym(c: str) -> str:
    """Yahoo 的代號寫法（BRK.B → BRK-B）。"""
    return str(c).replace(".", "-").replace("/", "-")


def _num(v) -> float | None:
    try:
        x = float(v)
    except (TypeError, ValueError):
        return None
    return x if math.isfinite(x) else None


def _f(v: float, d: int = 1) -> str:
    """幾位小數、千分位，四捨五入和頁面 JS 的 toLocaleString 同一個（26.65 → 26.7；Python 的 format 會寫 26.6），同一張卡兩段才不會寫出兩個數字。"""
    from decimal import ROUND_HALF_UP, Decimal
    return f'{Decimal(repr(float(v))).quantize(Decimal(1).scaleb(-d), ROUND_HALF_UP):,}'


def _px(x: float | None) -> str:
    """美股股價：兩位小數、千分位。"""
    return "—" if x is None else _f(x, 2)


# ── 為什麼選它：五個條件（順序同 ussxqm.KEYS） ──────────────────────────────────

def five_rows() -> list[tuple[str, str, str]]:
    """[(鍵, 名稱, 要多少)]；要多少照 ussxspec.QM 寫（規則改了這裡跟著改）。"""
    q = QX.QM
    return [("rs", "強度", f"要 {q['rs']:.0f} 以上"),
            ("d52h", "離 52 週高點", f"要在 {-q['d52h'] * 100:.0f}% 以內"),
            ("om", "營益率", f"要 {q['om'] * 100:.0f}% 以上"),
            ("roe", "近四季 ROE", f"要 {q['roe'] * 100:.0f}% 以上"),
            ("cap", "市值", f"要 {q['cap'] / 1e8:,.0f} 億美元以上")]


def five_ok(k: str, v: float | None) -> bool | None:
    """這一個數字有沒有過（沒有值＝None）。"""
    if v is None:
        return None
    q = QX.QM
    return v >= q[k]


def five_txt(k: str, v: float | None) -> str:
    if v is None:
        return "—"
    if k == "rs":
        return f"{v:.0f}"
    if k == "d52h":
        return "在高點" if v >= -0.0005 else f"低 {_f(-v * 100)}%"
    if k == "cap":                                            # 單位寫在「要 20 億美元以上」那一行（手機 320px 表格才放得下）
        b = v / 1e8
        return f"{_f(b, 0 if b >= 100 else 1)} 億"
    return f"{_f(v * 100)}%"


def _vals(v) -> dict[str, float | None]:
    keys = [k for k, _, _ in five_rows()]
    v = list(v or [])
    return {k: _num(v[i]) if i < len(v) else None for i, k in enumerate(keys)}


def _cell(k: str, v: float | None) -> str:
    ok = five_ok(k, v)
    mk = "" if ok is None else ('<i class="ucok">✓</i>' if ok else '<i class="ucno">✗</i>')
    return f"<td>{mk}{_e(five_txt(k, v))}</td>"


def why_html(c: str, n: dict, rank: tuple | None, hold: bool) -> str:
    """為什麼選它：五個條件的數字和要多少。拿著的股票兩欄＝買進那一週（met0，帳戶記的訊號日，那時五個都過）與這一週（met）；
    還沒買的只有這一週。下面一行講每個數字是什麼、買進以後只看 50 日線。"""
    met, met0 = (n.get("met") or {}).get(c), (n.get("met0") or {}).get(c)
    wk = n.get("wk")
    cols = []
    if hold and met0:
        cols.append((f'買進時<span>{_e(CPG._md(met0.get("wk")))} 那週</span>', _vals(met0.get("v"))))
    if met or not cols:
        cols.append((f'{"現在" if hold else "這週"}<span>{_e(CPG._md(wk))} 那週</span>', _vals(met)))
    if rank:
        sub = f'{CPG._md(wk)} 那週的名單第 {rank[0]} 名（共 {n.get("n_list", 0)} 檔）'
    elif hold:
        sub = f'{CPG._md(wk)} 那週不在名單上（拿著的只看 50 日線）'
    else:
        sub = ""
    head = "<tr><th></th>" + "".join(f"<th>{h}</th>" for h, _ in cols) + "</tr>"
    body = "".join(f'<tr><td class="l"><b>{_e(nm)}</b><span>{_e(req)}</span></td>' + "".join(_cell(k, v[k]) for _, v in cols) + "</tr>"
                   for k, nm, req in five_rows())
    empty = not met and not met0
    note = ("強度＝近 3、6、9、12 個月的漲幅（近 3 個月算兩倍）勝過幾 % 的美股（1～99）；營益率＝最近一季的營業利益 ÷ 營收；"
            "近四季 ROE＝近四季淨利 ÷ 股東權益；市值＝那週最後一個交易日的收盤 × 流通股數。")
    if QX.QM_OM_FIX:
        fx = QX.QM_OM_FIX["spike"] * 100
        note += (f"上一季營益率不到 {QX.QM['om'] * 100:.0f}%、這一季比上一季和去年同一季都高 {fx:.0f} 個百分點以上，"
                 "而且營業利益增加的比營收增加的多（賣資產這類一次性收入撐起來的），那一季不算。")
    if hold:
        note += "買進以後只看 50 日線，這幾個數字變差也照樣拿著。"
    return ('<h3>為什麼選它' + (f'<span class="sub">{_e(sub)}</span>' if sub else "") + "</h3>"
            + ('<p class="st">這週的五個數字還沒有（每週六更新）。</p>' if empty else
               f'<div class="tw"><table class="ucfv">{head}{body}</table></div><p class="note">{_e(note)}</p>'))


# ── 配置 ─────────────────────────────────────────────────────────────────────

def _last_px(cs: list) -> tuple[float | None, float | None]:
    """卡片資料的最後一個收盤與漲跌（%）。"""
    xs = [x for x in cs or [] if x is not None]
    if not xs:
        return None, None
    return xs[-1], (xs[-1] / xs[-2] - 1) * 100 if len(xs) > 1 and xs[-2] else None


def cfg_html(c: str, G: dict, h0: dict | None, W0: dict | None, px: float | None, cash: bool, rank: tuple | None = None) -> str:
    """配置：持有中（哪天買、買進價、現在、占全部資金、跌破 50 日線就賣；已經跌破＝哪天開盤賣）、待買進、這週賣掉了、
    名單上手上沒有的（有空位時照名單順序買）。數字都用 us_state 的結果（G），和配置頁那一列一樣。"""
    rows = {r["c"]: r for r in G["rows"]}
    todo = {x["c"]: x for x in G["todo"]}
    gone = {x["c"]: x for x in G["gone"]}
    lines = []
    if cash:
        lines.append("警訊：全部持股放現金中；下面是照規則該有的股票，警訊解除後照這樣買回。")
    if c in rows:
        r = rows[c]
        if r.get("new") and r.get("epx") is None:
            lines.append(f'持有中：{CPG._mdw(r["ent"])}開盤買進；買進價和漲跌等這週六的持股紀錄。占這條策略的錢約 {CPG._wp(r["w"])}。')
        else:
            if r.get("new"):                                       # 這週剛買的：買進價來自每天的檢查
                h0 = r
            epx = _num((h0 or {}).get("epx"))
            rr = r.get("r")
            hp = _num((h0 or {}).get("px"))
            if px is not None and hp and (h0 or {}).get("r") is not None:   # 漲跌照卡片的最新收盤（和標題的股價一致）
                rr = (1 + h0["r"]) * px / hp - 1
            now = f'，現在 <b>{_px(px)}</b>（<span class="{"up" if (rr or 0) >= 0 else "dn"}">{_pc(rr)}</span>）' if px is not None and rr is not None else ""
            bt, p0 = bool(r.get("bt")), _num(r.get("p0"))
            rl = (px / p0 - 1) if bt and px is not None and p0 else r.get("rl")
            live = (f'；上線以來（{CPG._md(QX.QM_LIVE)} 收盤起）<span class="{"up" if rl >= 0 else "dn"}">{_pc(rl)}</span>'
                    if bt and rl is not None else "")
            lines.append(f'持有中：{CPG._mdw(r["ent"])}買進 {_px(epx)}' + ("（回測）" if bt else "") + f'{now}{live}；占這條策略的錢 {CPG._wp(r["w"])}。')
        if r.get("sell"):
            lines.append(f'<b>{CPG._mdw(r["sell"])}開盤賣</b>（{CPG._md(r["trig"])} 收盤跌破 50 日線）。')
        else:
            ma, pct = _num((W0 or {}).get("ma")), _num((W0 or {}).get("pct"))
            if ma is None:
                ma, pct = _num((h0 or {}).get("ma")), r.get("pct")
            t = "收盤跌破 50 日線，就在下一個交易日開盤賣" if r.get("ab", True) else \
                "買進後還沒站上 50 日線：先站上、之後收盤再跌破，才在下一個交易日開盤賣"
            if ma is not None:
                t += f"：50 日線現在 <b>{_px(ma)}</b>"
                if pct is not None:
                    t += f'（收盤比它{"高" if pct >= 0 else "低"} {_f(abs(pct) * 100)}%）'
            lines.append(t + "。")
    elif c in todo:
        x = todo[c]
        if x["w"] > 1e-3:
            lines.append(f'待買進：<b>{CPG._mdw(x["d"])}開盤買</b>，約占這條策略的錢 {CPG._wp(x["w"])}。')
        else:
            lines.append(f'排在名單上，但現金不夠，{CPG._mdw(x["d"])}先不買。')
        lines.append("買了以後，收盤跌破 50 日線就在下一個交易日開盤賣。")
    elif c in gone:
        x = gone[c]
        lines.append(f'{CPG._mdw(x["on"])}開盤賣掉了' + (f'（{CPG._md(x["trig"])} 收盤跌破 50 日線）' if x.get("trig") else "") + "。")
    else:
        nf = G.get("nf")
        wk = (G.get("n") or {}).get("wk")
        lines.append("手上沒有" + (f"：{CPG._md(wk)} 那週名單第 {rank[0]} 名" if rank and wk else "") + "。有空位時照名單順序買。")
        if G.get("free"):
            lines.append(f'現在有 {G["free"]} 個空位' + (f'，{CPG._mdw(nf)}收盤看下一份名單，下一個交易日開盤買' if nf else "") + "。")
        else:
            lines.append(f'現在 {QX.QM_SLOTS} 個位子都滿，有空位才買' + (f'（{CPG._mdw(nf)}收盤看下一份名單）' if nf else "") + "。")
    return (f'<h3>策略<span class="sub">{_e(CPG.QM_NAME)}</span></h3>'
            + "".join(f'<p class="ucl">{t}</p>' for t in lines))


# ── 重點（和台股個股卡同一個寫法：幾句話＋六格數字；docs/lab_stock_page_plan.md 第 4.1 節） ─────────────────

def _pc(x: float | None, d: int = 1) -> str:
    """帶正負號的百分比（cfgpage._pc 的寫法、_f 的四捨五入）。"""
    t = "" if x is None else _f(abs(x) * 100, d)
    return "—" if x is None else ("" if not float(t.replace(",", "")) else "+" if x > 0 else "−") + t + "%"


def _kp(lbl: str, val: str, sub: str = "", cls: str = "") -> str:
    return f'<div class="kp"><span>{_e(lbl)}</span><b class="{cls}">{val}</b>' + (f"<em>{sub}</em>" if sub else "") + "</div>"


def _ud(x: float | None) -> str:
    return "" if x is None else ("up" if x >= 0 else "dn")


def sum_html(x: dict) -> str:
    """重點：六格（股價、比 50 日線、離 52 週高點、營收年增、營益率與 ROE、本益比或股價營收比）、好的地方與要留意的地方（points）、
    六格沒有的（近 1 個月、市值、下次財報、分析師看好幾位）。只用卡片已經有的資料；分析師的價位只放在「分析師」那一段。"""
    px = _num(x.get("px"))
    cs, ms = x.get("c") or [], x.get("m") or []
    ma = next((_num(v) for v in reversed(ms) if _num(v) is not None), None)
    pma = px / ma - 1 if px and ma else None
    hi = x.get("hi") or [None, None]
    hv = _num(hi[1]) if len(hi) > 1 else None
    off = min(0.0, px / hv - 1) if px and hv else None
    c21 = _num(cs[-22]) if len(cs) >= 22 else None
    m1 = px / c21 - 1 if px and c21 else None
    F = x.get("fin") or {}
    g = F.get("g") or []
    q = g[-1] if g else None
    V = F.get("v") or {}
    an = x.get("an") or {}
    pc = _pc
    L = []
    d = x.get("pd")
    pe, peh, ps, psh = _num(V.get("pe")), V.get("peh") or {}, _num(V.get("ps")), V.get("psh") or {}
    t = [f'{_e(CPG._md(d))} 收盤'] if d else []                  # 和台股「重點」一樣：標題不帶日期，日期寫在第一句
    if m1 is not None:
        t.append(f'近 1 個月 <b class="{_ud(m1)}">{pc(m1)}</b>')
    if V.get("cap"):
        t.append(f'市值 {_f(V["cap"], 0 if V["cap"] >= 100 else 1)} 億美元' if V["cap"] < 1e4 else f'市值 {_f(V["cap"] / 1e4, 2)} 兆美元')
    if t:
        L.append("；".join(t) + "。")
    nx = []
    eds = [d for d in an.get("ed") or [] if d]
    if eds and (not x.get("pd") or eds[-1] > x["pd"]):          # 已經過了的不寫（Yahoo 還沒更新）；兩個日期＝公司還沒公布、Yahoo 估的區間
        t = f'{CPG._md(eds[0])}～{CPG._md(eds[-1])}' if len(eds) > 1 else CPG._md(eds[0])
        nx.append(f'下次財報 <b>{_e(t)}</b>' + ("（Yahoo 估的日期）" if an.get("ede") else ""))
    rc = an.get("rc") or []
    if len(rc) >= 5 and any(rc):                                # 評等的家數（和估 EPS 的分析師人數不一定一樣）
        nx.append(f'分析師評等：看好 {rc[0] + rc[1]}、中立 {rc[2]}、看淡 {rc[3] + rc[4]}')
    if nx:
        L.append("；".join(nx) + "。")
    k = [_kp("股價", _px(px), f'當天 {pc(x["ch"] / 100, 2)}' if x.get("ch") is not None else "", _ud(x.get("ch"))),
         _kp("比 50 日線", "—" if pma is None else pc(pma), f"50 日線 {_px(ma) if ma < 1000 else _f(ma, 0)}" if ma else "", _ud(pma)),
         _kp("離 52 週高點", "—" if off is None else ("在高點" if off >= -0.0005 else pc(off)), _ymd(hi[0], d) if hi[0] else ""),
         _kp("營收年增", "—" if not q or q[3] is None else pc(q[3]), (CPG._md(q[0]) + (f"・{_f(q[2], 0 if q[2] >= 10 else 1)} 億" if q[2] is not None else "")) if q else "", _ud(q[3]) if q else ""),
         _kp_margin(q, V), _kp_value(pe, peh, ps, psh, V)]
    good, warn = points(x)
    gb = (lambda t, c, xs: f'<div class="ucg {c}"><h4>{t}</h4>' + ("<ul>" + "".join(f"<li>{v}</li>" for v in xs) + "</ul>" if xs else '<p class="st">照下面這些數字，沒有特別突出的。</p>') + "</div>")
    return "<h3>重點</h3>" + '<div class="kpis">' + "".join(k) + "</div>" + \
        '<div class="ucgb">' + gb("好的地方", "g", good) + gb("要留意的地方", "w", warn) + "</div>" + \
        '<ul class="sum">' + "".join(f"<li>{t}</li>" for t in L) + "</ul>"


def _p1(v: float) -> str:
    return f"{_f(v * 100)}%".replace("-", "−")


def _kp_margin(q: list | None, V: dict) -> str:
    """營益率；公司不申報營業利益的（銀行、保險、藥廠）寫稅前淨利率，都沒有的寫淨利率、ROE。"""
    r = list(q or []) + [None] * 11
    roe = f"ROE {_p1(r[9])}" if r[9] is not None else "股東權益是負的" if V.get("eqn") else ""
    for k, t in ((5, "營益率"), (10, "稅前淨利率"), (6, "淨利率")):
        if r[k] is not None:
            return _kp(t, _p1(r[k]), roe)
    return _kp("近四季 ROE", "—" if r[9] is None else _p1(r[9]), "股東權益是負的" if V.get("eqn") else "")


def _kp_value(pe: float | None, peh: dict, ps: float | None, psh: dict, V: dict) -> str:
    if pe:
        return _kp("本益比", f"{PE_MAX} 倍以上" if pe > PE_MAX else f"{_f(pe)} 倍", f'中間值 {_f(peh["p50"])} 倍' if peh.get("p50") else "")
    if ps:
        return _kp("股價營收比", f"{_f(ps)} 倍", f'中間值 {_f(psh["p50"])} 倍' if psh.get("p50") else "近四季虧損" if V.get("loss") or (V.get("ttm") or 0) < 0 else "")
    if V.get("loss"):
        return _kp("本益比", "虧損", "近四季")
    return _kp("淨值比", f'{_f(V["pb"])} 倍') if V.get("pb") else _kp("本益比", "—")


def _n2(v: float) -> str:
    return _f(v, 2).replace("-", "−")


def _span(h: dict) -> str:
    """和自己比的那段時間：五年都有的寫近 5 年，上市不滿五年、或中間有虧損不能比的寫能比的年數。"""
    return "近 5 年" if h.get("n", 0) >= 234 else f"能比的 {max(2, round(h.get('n', 0) / 52))} 年裡"


def _vs(h: dict) -> str:
    s = _span(h)
    return f"，是{s}最低" if h["pct"] <= 0 else f"，是{s}最高" if h["pct"] >= 100 else f'，{s}有 {h["pct"]}% 的時候比現在低'


PT_N = 4                      # 好的地方、要留意的地方各最多幾條


def ni_rows(g: list) -> list:
    """每一季的淨利（億）與年增：[[淨利, 比去年同一季], …]，和 g 同一個順序。整家公司都沒有單季 EPS 的（分成好幾種股票的 Visa、
    在國外申報的 Spotify）用它代替 EPS。淨利＝淨利率 × 營收（g 裡的兩欄）；去年同一季虧損的年增＝None（JS 的 ucNi 同一個算法）。"""
    ni = [None if len(r) < 7 or r[6] is None or r[2] is None else r[6] * r[2] for r in g]
    out = []
    for i, r in enumerate(g):
        j = next((j for j in range(i - 1, -1, -1) if 350 <= (_d(r[0]) - _d(g[j][0])).days <= 380), None)
        p = ni[j] if j is not None else None
        out.append([ni[i], ni[i] / p - 1 if ni[i] is not None and p and p > 0 else None])
    return out


def same_ly(q: list, ly: list | None) -> bool:
    """去年同一季那一列能不能拿來比利潤率：那一季的營收後來重編過（年增用的是重編後的）＝不能（JS 的 ucSame 同一條）。"""
    return bool(ly) and (q[3] is None or not q[2] or not ly[2] or q[3] <= -1 or abs(q[2] / (1 + q[3]) / ly[2] - 1) <= LY_TOL)


def no_eps(g: list) -> bool:
    return bool(g) and all(r[7] is None for r in g) and any(len(r) > 6 and r[6] is not None and r[2] is not None for r in g)


def points(x: dict) -> tuple[list[str], list[str]]:
    """一眼看懂：好的地方、要留意的地方（docs/lab_uscard80_plan.md 第 8.2 節）。固定規則、只寫已經發生的數字，照順序取前 PT_N 條；門檻寫死在這裡。"""
    F, V, an, sx = x.get("fin") or {}, (x.get("fin") or {}).get("v") or {}, x.get("an") or {}, x.get("sx") or {}
    g, T, px = F.get("g") or [], sx.get("tech") or {}, _num(x.get("px"))
    G, W = [], []
    q = g[-1] if g else None
    n = (lambda v: abs(v) * 100)
    pct = (lambda v: f"{_f(n(v), 0)}%")
    ly = next((r for r in reversed(g[:-1]) if q and 350 <= (_d(q[0]) - _d(r[0])).days <= 380), None)
    loss = bool(V.get("loss")) or (V.get("ttm") is not None and V["ttm"] <= 0)
    rn = "淨利息收入" if (F.get("src") or {}).get("nii") else "營收"
    en, e0, ey = "EPS", q[7] if q else None, q[8] if q else None
    if no_eps(g):
        en, (e0, ey) = "淨利", ni_rows(g)[-1]
    core, down = "", False                                     # EPS 變動和本業差很多（投資損益、稅、一次性項目）：同一句寫本業（營業利益）變多少
    if q and ly and same_ly(q, ly) and ey is not None and None not in (q[2], q[5], ly[2], ly[5]) and q[5] > 0 and ly[5] > 0:
        o = q[2] * q[5] / (ly[2] * ly[5]) - 1
        if ey <= -0.1 and o >= 0.05 or ey >= 0.25 and o <= ey / 2:
            down = ey > 0 and o <= -0.03                       # EPS 多、本業反而少（META 去年被一次性的稅壓低）：放在要留意的
            core = ("，但" if down else "，") + "本業賺的" + ("差不多" if abs(o) < 0.03 else f'{"多" if o > 0 else "少"} {pct(o)}')
    if loss:
        W.append("近四季合計還在<b>虧損</b>" + ("，不過最近一季賺錢了" if (e0 or 0) > 0 else ""))
    if q:
        y = q[3]
        if y is not None and y >= 0.25:
            p = g[-2][3] if len(g) > 1 else None
            G.append(f"最近一季{rn}比去年同一季多 <b>{pct(y)}</b>" + ("，成長比上一季快" if p is not None and y > p + 0.01 else ""))
        elif y is not None and y <= -0.03:
            W.append(f"最近一季{rn}比去年同一季少 <b>{pct(y)}</b>")
        if loss:
            pass
        elif ey is not None and ey >= 0.25:
            sp = " " if en == "EPS" else ""
            (W if down else G).append(f"最近一季{sp}{en}{sp}比去年同一季多 <b>{pct(ey)}</b>{core}" if ey <= 3 else f"最近一季{sp}{en}{sp}是去年同一季的 <b>{_f(1 + ey, 0)} 倍</b>{core}")
        elif e0 is not None and e0 < 0:
            W.append("最近一季<b>虧損</b>" + ("（去年同一季是賺錢的）" if ey is not None else ""))
        elif ey is not None and ey <= -0.1:
            sp = " " if en == "EPS" else ""
            W.append(f"最近一季{sp}{en}{sp}比去年同一季少 <b>{pct(ey)}</b>{core}")
        mv = [(q[k] - ly[k], k, t) for k, t in ((4, "毛利率"), (5, "營益率"), (10, "稅前淨利率"))
              if ly and same_ly(q, ly) and len(q) > k and len(ly) > k and None not in (q[k], ly[k])
              and not (k == 10 and q[5] is not None)]              # 有營益率的公司：稅前淨利率的變動多半是投資損益（NEE、GOOGL），不拿來說好壞
        for L, w in ((G, 1), (W, -1)):                             # 變高、變低各寫變動最大的那個（META 毛利率少 3 個百分點、營益率少 20 個），2 個百分點以上才寫
            d, k, t = max(((r[0] * w, *r[1:]) for r in mv), key=lambda r: (round(r[0], 3), -r[1]), default=(0, 0, ""))
            if d >= 0.02:
                L.append(f'{t} <b>{_p1(q[k])}</b>，比去年同一季的 {_p1(ly[k])} {"高" if w > 0 else "低"}')
        if q[9] is not None and 0.2 <= q[9] <= 1:
            G.append(f"近四季 ROE <b>{pct(q[9])}</b>")
    if V.get("eqn"):
        W.append("股東權益是<b>負的</b>，ROE、淨值比都不能算")
    for k, t in (("peh", "本益比"), ("psh", "股價營收比")):
        h, v = V.get(k) or {}, _num(V.get("pe" if k == "peh" else "ps"))
        if v and h.get("pct") is not None:
            if h["pct"] >= 80:
                W.append(f'{t} {_f(v)} 倍，{_span(h)}有 <b>{h["pct"]}%</b> 的時候比現在低（偏貴）' if h["pct"] < 100 else f'{t} {_f(v)} 倍，是{_span(h)}<b>最高</b>')
            elif h["pct"] <= 20:
                G.append(f'{t} {_f(v)} 倍，{_span(h)}只有 <b>{h["pct"]}%</b> 的時候比現在低（偏便宜）' if h["pct"] > 0 else f'{t} {_f(v)} 倍，是{_span(h)}<b>最低</b>')
    if (_num(V.get("pe")) or 0) >= 100 and (V.get("peh") or {}).get("pct", 0) < 80:
        W.append("本益比" + (f'超過 <b>{PE_MAX} 倍</b>' if V["pe"] > PE_MAX else f'高達 <b>{_f(V["pe"], 0)} 倍</b>') + "，獲利要再成長很多才跟得上股價")
    m50, m200, hi, rs = T.get("m50"), T.get("m200"), T.get("hi"), T.get("rs")
    if rs is not None and rs >= 80:
        G.append(f"近一年股價漲得比 <b>{_f(rs, 0)}%</b> 的美股多")
    elif rs is not None and rs <= 30:
        W.append(f"近一年股價只比 <b>{_f(rs, 0)}%</b> 的美股強")
    if px and m200 and px < m200:
        W.append(f"股價在 200 日線<b>下面</b>（低 {pct(px / m200 - 1)}）")
    if px and m50 and px / m50 - 1 >= 0.25:
        W.append(f"股價比 50 日線高 <b>{pct(px / m50 - 1)}</b>，短線漲得多")
    if px and hi and px / hi - 1 <= -0.3:
        W.append(f"離 52 週高點還有 <b>{pct(px / hi - 1)}</b>")
    eh = [r for r in an.get("eh") or [] if r[1] is not None and r[2] is not None]
    if len(eh) >= 4:
        b = sum(r[1] > r[2] for r in eh)
        if b == len(eh):
            G.append(f"近 {len(eh)} 季 EPS 都比分析師估的高")
        elif b <= len(eh) - 2:
            W.append(f"近 {len(eh)} 季有 {len(eh) - b} 季 EPS 沒有比分析師估的高")
    y0 = fy_now(an, q[0] if q else None)
    e, t90 = _num((y0.get("e") or [None])[0]), _num(y0.get("t90"))
    if e is not None and t90 and abs(e - t90) / abs(t90) >= 0.05:
        (G if e > t90 else W).append(f'分析師近 90 天把 {y0["end"][:4]} 年的 EPS 預估從 {_n2(t90)} <b>調{"高" if e > t90 else "低"}到 {_n2(e)}</b>')
    sh = ((x.get("chip") or {}).get("sh") or [None])[0]
    if sh is not None and sh >= 0.1:
        W.append(f"被借去放空的股票占流通股 <b>{pct(sh)}</b>")
    return G[:PT_N], W[:PT_N]


# ── 公司 ─────────────────────────────────────────────────────────────────────

def _ymd(x: str, day: str | None) -> str:
    """和 day 不同年的日期帶年份：2025/12/23。"""
    return (f"{x[:4]}/" if day and x[:4] != day[:4] else "") + CPG._md(x)


def co_html(c: str, intro: str) -> str:
    y = ysym(c)
    return ('<h3>公司</h3>' + (f'<p class="ucl">{_e(intro)}</p>' if intro else '<p class="st">簡介還沒有（每天下午補）。</p>')
            + f'<p class="uclk"><a href="{YF}{_e(y)}" target="_blank" rel="noopener">Yahoo Finance</a>'
            f'<a href="{SEC}{_e(y)}" target="_blank" rel="noopener">SEC 申報文件</a></p>')


# ── 分析師（數字給瀏覽器排；文字在 JS 的 ucAn） ──────────────────────────────────

def _fill_e(an: dict | None) -> dict | None:
    """Yahoo 換年度時今年度的預估那一格有時是空的（博通 2027 年度），「目前的預估」那一格有：拿來用（家數沒有；去年＝用它給的年增率反推）。"""
    out = an
    for k in ("y0", "y1"):
        y = (an or {}).get(k) or {}
        t, e, g = _num((y.get("t") or [None])[0]), y.get("e") or [], _num(y.get("eg"))
        if t is not None and (not e or _num(e[0]) is None):
            ya = round(t / (1 + g), 2) if g is not None and g > -1 and t > 0 else None
            out = {**out, k: {**y, "e": [t, None, None, None, ya]}}
    return out


def fix_fy(an: dict | None, F: dict | None) -> dict | None:
    """Yahoo 換年度時期末日會慢：博通 2026/11/1 結束的年度 12/9 公布完，預估已經是下一年度的、還標 2026-10-31。
    「去年營收」和標的那一年財報四季合計一樣（1% 以內）＝標的那一年就是去年，今年、明年的期末日都往後一年。"""
    an = _fill_e(an)
    y0, q = (an or {}).get("y0") or {}, (F or {}).get("q") or []
    ly = _num((y0.get("r") or [None] * 5)[4])
    if not ly or not y0.get("end"):
        return an
    i = next((i for i, r in enumerate(q) if abs((_d(r[0]) - _d(y0["end"])).days) <= 20), None)
    n = None if i is None else UF.ttm(q, i, 2)
    if not n or abs(n / 100 / ly - 1) > 0.01:
        return an
    nx = (lambda y: {**y, "end": f'{int(y["end"][:4]) + 1}{y["end"][4:]}'} if y and y.get("end") else y)
    return {**an, "y0": nx(y0), "y1": nx(an.get("y1"))}


def _an(a: dict | None) -> dict | None:
    """uscard 的分析師紀錄 → 頁面用的精簡版：家數、tp＝分析師的價位 [平均, 中位, 最高, 最低]、評等 5 格、
    今年／明年 {end, e: [平均, 家數, 去年], t90: 90 天前, r: [營收, 去年營收]（億美元）}、財報日、
    eh＝近 4 季實際 vs 預估 EPS、ud＝最近的評等調整（第 4 節 (d)）。"""
    if not a:
        return None
    out = {"n": a.get("n"), "tp": a.get("tp"), "rc": a.get("rc"), "ed": a.get("ed"), "ede": a.get("ede"),
           "eh": a.get("eh"), "ud": [[r[0], r[1], r[2], _rate(r[3]), _rate(r[4]), *r[5:7]] for r in (a.get("ud") or [])[:8]] or None}
    for k in ("y0", "y1"):
        y = a.get(k)
        if not y:
            continue
        e, r, t = y.get("e") or [], y.get("r") or [], y.get("t") or []
        out[k] = {"end": y.get("end"),
                  "e": [e[0], e[3], e[4]] if len(e) >= 5 else None,
                  "t90": t[4] if len(t) >= 5 else None,
                  "r": [r[0], r[4]] if len(r) >= 5 else None}
    return {k: v for k, v in out.items() if v is not None}


def _rate(x: str | None) -> str:
    """券商的評等 → 「看好（Overweight）」；認不得的照原文。"""
    zh = ZH.rate(x)
    return f"{zh}（{x}）" if zh else str(x or "")


# ── 籌碼：做空、法人與內部人持股、內部人買賣（Yahoo；第 4 節 (d)） ──────────────────────

_TX = [(r"^Sale at price ([\d.,]+)(?: - ([\d.,]+))? per share\.?$", "賣出"),
       (r"^Purchase at price ([\d.,]+)(?: - ([\d.,]+))? per share\.?$", "買進"),
       (r"^Conversion of Exercise of derivative security at price ([\d.,]+)(?: - ([\d.,]+))? per share\.?$", "執行選擇權"),
       (r"^Stock Award\(Grant\) at price ([\d.,]+)(?: - ([\d.,]+))? per share\.?$", "公司給股"),
       (r"^Disposition", "處分"),
       (r"^Stock Gift at price ([\d.,]+)(?: - ([\d.,]+))? per share\.?$", "贈與")]


def tx_text(t: str) -> str:
    """Yahoo 的內部人交易說明 → 中文（認不得的照原文）。"""
    import re
    t = (t or "").strip()
    if not t:
        return "（沒有說明）"
    for pat, zh in _TX:
        m = re.match(pat, t)
        if m:
            if not m.groups():
                return zh
            a, b = m.group(1), m.group(2)
            if zh in ("公司給股", "贈與") or (a and float(a.replace(",", "")) == 0):
                return zh
            return f"{zh}，每股 {a}" + (f"～{b}" if b else "")
    return t


SHORT_MIN, SHORT_OLD_D = 0.001, 75                             # 做空占流通股不到 0.1%＝不是普通股的數字；資料超過 75 天＝停住了（每月公布兩次）


def chips(a: dict | None, at: str | None = None) -> dict | None:
    """uscard 的分析師紀錄 → 籌碼段：{"sh": [做空占流通股, 回補天數, 做空股數, 上個月, 資料日], "mh": [內部人, 法人, 法人家數],
    "ns": [期間, 買筆數, 買股數, 賣筆數, 賣股數, 淨買股數, 淨買占內部人持股], "tx": [[日期, 姓名, 職稱, 中文說明, 股數, 金額]],
    "shx": 做空不寫的原因}；at＝卡片的資料日；都沒有＝None。"""
    if not a:
        return None
    out = {k: a[k] for k in ("sh", "mh", "ns") if a.get(k)}
    sh = out.get("sh")
    if sh and at and sh[4] and (_d(at) - _d(sh[4])).days > SHORT_OLD_D:
        out["shx"] = "old"                                     # CBOE：Yahoo 停在 2018 年
        del out["sh"]
    elif sh and sh[0] is not None and sh[0] < SHORT_MIN:
        out["shx"] = "cls"                                     # 有特別股的（BAC、NEE、BNY…）Yahoo 給的是特別股的做空，只有幾萬股
        del out["sh"]
    if a.get("tx"):
        out["tx"] = [[r[0], r[1], ZH.role(r[2]) or r[2], tx_text(r[3]), r[4], r[5]] for r in a["tx"][:8]]
    return out or None


# ── 飆股檢查＋技術面（《超級績效》的條件換成美股資料；第 4 節 (f)） ─────────────────────

def _ma(xs: list, n: int, k: int) -> float | None:
    """第 k 天往前 n 天收盤的平均（中間有缺的就不算）。"""
    if k - n + 1 < 0:
        return None
    w = xs[k - n + 1:k + 1]
    return None if any(v is None for v in w) else sum(w) / n


def sx_check(g: list | None, rec: dict, cal: list, rs: float | None, V: dict | None = None) -> dict:
    """g＝growth_rows（近 12 季）；rec＝卡片資料（每天收盤 c、50 日線 m、52 週高點 hi）；rs＝這週的強度；V＝valuation（近四季虧損、股東權益是負的）。
    最近一季還在虧損＝EPS 那三條、ROE 都不符合（不是資料不夠）；去年同一季虧損、今年賺錢的，年增算不出來＝資料不夠。
    → {"ck": [[鍵, 條件, 符合（None＝資料不夠）]], "tt": [[條件, 符合]]（趨勢樣板 8 項）, "tech": {…}}。"""
    g = g or []
    en = "EPS"
    if no_eps(g):                                              # 沒有每季 EPS 的：三條都改用淨利（標題也寫淨利）
        en, g = "淨利", [[*r[:7], *n, *r[9:]] for r, n in zip(g, ni_rows(g))]

    def at(i, k):                                              # 倒數第幾季；中間缺一季的（NEE 合併後換編號）往前都不算，不拿隔了半年的當上一季
        if not -len(g) <= i < len(g) or (i < 0 and (_d(g[-1][0]) - _d(g[i][0])).days > 100 * (-i - 1) + 5):
            return None
        return g[i][k]

    def yoy_row(i):                                            # 去年同一季那一列（季底差 350～380 天）
        if not g or abs(i) > len(g):
            return None
        e = _d(g[i][0])
        for j in range(len(g) + i - 1, -1, -1):
            n = (e - _d(g[j][0])).days
            if 350 <= n <= 380:
                return g[j]
            if n > 380:
                break
        return None

    gt = (lambda a, b: None if a is None or b is None else a > b)
    ge = (lambda a, b: None if a is None else a >= b)
    ey0, ey1, ey2 = at(-1, 8), at(-2, 8), at(-3, 8)
    ry0, ry1, ry2 = at(-1, 3), at(-2, 3), at(-3, 3)
    gm0, gm1, gm2 = at(-1, 4), at(-2, 4), at(-3, 4)
    ly = yoy_row(-1)
    red = at(-1, 7) is not None and at(-1, 7) <= 0             # 最近一季虧損
    ups = [gt(a, b) for a, b in ((ey0, ey1), (ey1, ey2), (ry0, ry1), (ry1, ry2), (gm0, gm1), (gm1, gm2))]
    c33 = False if red or False in ups else None if None in ups else True
    ck = [["ey25", f"最新一季 {en} 比去年同一季多 25% 以上" if en == "EPS" else "最新一季淨利比去年同一季多 25% 以上", False if red else ge(ey0, 0.25)],
          ["eacc", f"{en}{' ' if en == 'EPS' else ''}成長在加速（這一季的年增比上一季高）", False if red else gt(ey0, ey1)],
          ["ry25", "最新一季營收比去年同一季多 25% 以上", ge(ry0, 0.25)],
          ["racc", "營收成長在加速（這一季的年增比上一季高）", gt(ry0, ry1)],
          ["gmd", "毛利率比去年同一季高", gt(gm0, ly[4] if ly and same_ly(g[-1], ly) else None)],
          ["c33", f"連三季變好：{en}{' ' if en == 'EPS' else ''}年增、營收年增、毛利率都一季比一季高", c33],
          ["roe15", "近四季 ROE 15% 以上", False if (V or {}).get("loss") else ge(at(-1, 9), 0.15)]]
    cs = rec.get("c") if len(rec.get("c") or []) == len(cal) else []
    ms = rec.get("m") if len(rec.get("m") or []) == len(cal) else []
    k = max((i for i, v in enumerate(cs) if v is not None), default=None)
    tech: dict = {}
    tt: list = []
    if k is not None:
        px = cs[k]
        m20, m150, m200 = _ma(cs, 20, k), _ma(cs, 150, k), _ma(cs, 200, k)
        m50 = ms[k] if k < len(ms) and ms[k] is not None else _ma(cs, 50, k)
        m200p = _ma(cs, 200, k - 20) if k >= 20 else None
        win = [v for v in cs[max(0, k - 251):k + 1] if v is not None]
        lo = min(win) if win else None
        hi = (rec.get("hi") or [None, None])[1] or (max(win) if win else None)
        p50 = _ma(cs, 50, k)
        tech = {"m50d": 1 if m50 and p50 and abs(m50 / p50 - 1) > 0.005 else None, "px": px, "m20": m20, "m50": m50, "m150": m150, "m200": m200, "hi": hi, "lo": lo, "rs": rs}
        both = (lambda a, b: None if a is None or b is None else a and b)
        tt = [["股價在 150 日與 200 日線之上", both(gt(px, m150), gt(px, m200))],
              ["150 日線高於 200 日線", gt(m150, m200)],
              ["200 日線上揚（比 20 個交易日前高）", gt(m200, m200p)],
              ["50 日線高於 150、200 日線", both(gt(m50, m150), gt(m50, m200))],
              ["股價在 50 日線之上", gt(px, m50)],
              ["股價比 52 週低點高 30% 以上", None if not lo else px >= lo * 1.3],
              ["股價在 52 週高點 25% 以內", None if not hi else px >= hi * 0.75],
              ["強度 70 以上", ge(rs, 70)]]
        tech = {k2: (None if v is None else round(v, 2)) for k2, v in tech.items()}
    return {"ck": ck, "tt": tt, "tech": tech}


# ── 成長、獲利、估值（SEC 季報＋股價；docs/lab_review_plan.md 第 4 節 (b)(c)） ─────────────────────

CUR = {"USD": "美元", "EUR": "歐元", "GBP": "英鎊", "CNY": "人民幣", "JPY": "日圓", "CAD": "加幣", "CHF": "瑞士法郎", "DKK": "丹麥克朗", "TWD": "台幣"}      # 財報的幣別
NC = 13               # 季報摘要一列有幾欄（usfin VER 4）
NQ_SHOW = 12          # 成長、獲利畫近幾季
PE_MAX = 300          # 本益比超過這個不算進自己的歷史（獲利接近 0 的那幾季）
PE_MIN_N = 104        # 和自己比至少要幾週（兩年）
PE_YTOL = 1.5         # 自己算的和 Yahoo 算好的差到幾倍以上＝不是同一種東西，不用 Yahoo 的
PE_YEARS = 5
PB_TOL = 1.03         # 自己算的每股淨值比 Yahoo 高 3% 以上、又沒有特別股的資料＝沒扣到特別股
LY_TOL = 0.01         # 去年同季的營收後來改了 1% 以上（重編）：那一季的利潤率不拿來比


def _d(x: str) -> date:
    return date.fromisoformat(x)


def _monday(d: str) -> str:
    x = _d(d)
    return (x - timedelta(days=x.weekday())).isoformat()


def weekly_px(rec: dict, cal: list) -> list[tuple[str, float]]:
    """卡片資料的一檔 → 每週一點 [(那週最後一個交易日, 收盤)]：更早的每週點（wk）＋近一年每天的收盤併成每週；同一週併成一點。"""
    out: dict[str, list] = {}
    for w in rec.get("wk") or []:
        if w and w[1] is not None:
            out[_monday(w[0])] = [w[0], float(w[1])]
    cs = rec.get("c") or []
    for i, d in enumerate(cal):
        c = cs[i] if i < len(cs) else None
        if c is not None:
            out[_monday(d)] = [d, float(c)]
    return [(v[0], v[1]) for _, v in sorted(out.items())]


_split_after = UF.split_after                               # 公布日以後的分割倍數（分拆子公司的不算；和季報摘要同一套）
_yoy, _four, _roe = UF.yoy, UF.four, UF.roe                 # 單季算法和同產業比較共用（usfin）


def _r(x, n=4):
    return None if x is None else round(x, n)


def growth_rows(F: dict, spl: list | None = None) -> list[list]:
    """近 NQ_SHOW 季：[季底, 公布日, 營收（億美元）, 營收年增, 毛利率, 營益率, 淨利率, EPS, EPS 年增, 近四季 ROE, 稅前淨利率]。
    EPS 在季報摘要裡已經換算到 F["sd"] 那天的股數，之後才分割的（spl）這裡接著換算。"""
    q, sd, y8, nii = F.get("q") or [], F.get("sd") or "", F.get("y8") or {}, F.get("nii")
    out = []
    for i in range(max(0, len(q) - NQ_SHOW), len(q)):
        e, fd, rev, gp, oi, ni, eps = q[i][:7]
        pt = q[i][UF.PT] if len(q[i]) > UF.PT else None
        eps = None if eps is None else round(eps / _split_after(spl, max(fd, sd)), 4)
        mg = (lambda v: None if v is None or not rev or rev <= 0 or nii else v / rev)          # 營收是淨利息收入的，淨利率沒有意義（NLY −184%）
        out.append([e, fd, _r(rev / 100 if rev is not None else None, 2), _r(y8[e] if e in y8 else _yoy(q, 2, i)), _r(mg(gp)), _r(mg(oi)), _r(mg(ni)),
                    eps, _r(_yoy(q, 6, i)), _r(_roe(q, i)), _r(mg(pt))])
    return out


def align(F: dict | None, er: dict | None) -> dict | None:
    """季報摘要和財報分頁（earn_us.json 的一列）對齊：同一季的營收、淨利與去年同季一律用財報分頁那一份（站在那一季自己的財報看，重編過的去年
    數字也有；季報摘要只存第一次公布的），近 12 季的營收與年增也用它的（"q12"）——同一家公司兩個地方不會寫出兩個數字，整條營收同一個口徑。
    摘要沒有的那幾季（外國公司、公司換了申報項目、合併後換編號）補上，毛利等欄位空白。"""
    if not er or not er.get("in") or not er.get("end"):
        return F
    F = {**(F or {}), "q": [list(r) + [None] * (NC - len(r)) for r in (F or {}).get("q") or []]}
    q, e0 = F["q"], _d(er["end"])
    at = (lambda e: next((r for r in q if abs((_d(r[0]) - e).days) <= 15), None))
    m = (lambda v: None if v is None else round(v / 1e6, 3))
    for k in ("cur", "nii"):
        if er.get(k):
            F[k] = er[k]
    r = at(e0)
    if r is None and (not q or _d(q[-1][0]) < e0):
        r = [er["end"], str(er.get("rt") or er["end"])[:10]] + [None] * (NC - 2)
        F["yq"] = int(er.get("rev_src") != "sec")
        q.append(r)
    if r is not None:
        rt = str(er.get("rt") or "")[:10]
        if r[0] < rt < r[1]:                                   # 公布日寫財報新聞稿那天（輝達 11/17），不是季報送件那天（12/9）
            r[1] = rt
    F["y8"] = {}
    q12 = er.get("q12") or []
    ov = [(x[1] / 1e6, t[2]) for x in q12 if x[1] and (t := at(_d(x[0]))) and t[2]]          # 摘要的營收和這一條重疊的幾季都差不多＝同一個口徑
    same = bool(ov) and all(abs(b / a - 1) <= EU.LV_TOL["rev"] for a, b in ov if a)
    for e, rev, y, ni, nly, rt, redo, *n2 in q12:
        t = at(_d(e))
        if t is None:
            if rev is None and ni is None:
                continue
            t = [e, rt or (_d(e) + timedelta(days=45)).isoformat()] + [None] * (NC - 2)      # 公布日只用來排先後
            q.append(t)
            q.sort(key=lambda r: r[0])
        if redo:
            F.setdefault("redo", []).append(t[0])
            _restated(q, q.index(t), ni, {x[0]: x[4] for x in q12})
        elif t[5] is None:
            n = min((x for x in F.get("sh") or [] if abs((_d(x[0]) - _d(t[0])).days) <= 75), key=lambda x: abs((_d(x[0]) - _d(t[0])).days), default=None)
            if n2 and n2[0] and t[6] and n:                    # Yahoo 兩種口徑不一樣（AVAV）：挑和申報的 EPS × 封面股數比較合的那個
                ni = min((ni, n2[0]), key=lambda v: abs(v / 1e6 - t[6] * n[2]))
            t[5] = m(ni)
        t[9] = m(nly) if t[9] is None and nly is not None else t[9]
        chg = redo or rev is None or not t[2] or abs(rev / 1e6 / t[2] - 1) > 0.005
        if rev is not None or not same:                        # 這一條沒有的那一季：摘要的同一個口徑才留
            t[2] = m(rev)
        if y is not None or chg:                               # 數字和摘要一樣、只是這一份沒有去年同季的（最舊那一季）：照摘要自己的去年算
            F["y8"][t[0]] = None if y is None else round(y / 100, 4)
    if r is not None:
        if er.get("rev") is not None:
            r[2], y = m(er["rev"]), er.get("rev_yoy")
            r[8] = None if y is None else round(r[2] / (1 + y / 100), 3)
        if er.get("ni") is not None:
            r[5], r[9] = m(er["ni"]), m(er.get("ni_ly"))
    for e, oi, pt, eq in er.get("yt") or []:                   # Yahoo 財報口徑（逐季和證監會的對過：股東權益、稅前淨利一樣；營業利益算法不同，整季都沒有申報的才用）
        t = at(_d(e))
        if t is None:
            continue
        t[7], n7 = m(eq) if t[7] is None else t[7], t[7]
        if t[0] in (F.get("redo") or ()):                      # Yahoo 的這一季也是全年減前三季，一樣混在一起
            continue
        if n7 is None and all(t[j] is None for j in (3, 4, UF.PT)):
            t[4] = m(oi)
        t[UF.PT] = m(pt) if t[UF.PT] is None else t[UF.PT]
    for k, (_, y) in enumerate(reversed(er.get("rev8") or [])):
        t = at(e0 - timedelta(days=round(91.3 * k)))
        if t is not None and y is not None:
            F["y8"][t[0]] = round(y / 100, 4)
    return F


def _restated(q: list, i: int, ni: float | None, lys: dict) -> None:
    """第 i 季是第四季、那一年的全年重編過（earnus.card_q 的「重編」）：淨利＝財報資料那一份，沒有就用重編後的全年減重編後的前三季
    （全年＝摘要那四季合計，前三季＝下一年三季的財報寫的去年同季）；EPS 照同樣的倍數調。去年同季沒有重編過的數字＝0（年增不算）。原地改。"""
    r = q[i]
    new = None if ni is None else ni / 1e6
    old = [x[5] for x in q[i - 3:i + 1]] if i >= 3 else [None]
    nx = [next((v for e, v in lys.items() if abs((_d(e) - _d(x[0])).days) <= 15), None) for x in q[i + 1:i + 4]]
    if new is None and None not in old and len(nx) == 3 and None not in nx:
        new = sum(old) - sum(nx) / 1e6
    r[6] = None if None in (new, r[5], r[6]) or not r[5] or new / r[5] <= 0 else round(r[6] * new / r[5], 4)
    r[5] = None if new is None else round(new, 3)
    r[9] = r[10] = 0
    r[3] = r[4] = r[UF.PT] = None                              # 毛利、營業利益、稅前淨利＝重編後的全年 − 重編前的前三季，兩種口徑混在一起，不寫


def _ttm_at(q: list, spl: list, t: str, sd: str = "") -> float | None:
    """t 那天拿得到的近四季 EPS（公布日不晚於 t 的最後四季、要連續；換算成現在的股數，sd＝季報摘要已經換算到哪一天）。"""
    ok = [i for i, r in enumerate(q) if r[1] <= t]
    if len(ok) < 4 or not UF.fresh([q[ok[-1]]], t):            # 最近一季停在很久以前（公司換了申報項目）＝沒有，不拿舊的算
        return None
    i = ok[-1]
    ix = _four(q, i)
    if not ix or any(j not in ok for j in ix):
        return None
    es = [q[j][6] for j in ix]
    if None in es:
        return None
    return sum(e / _split_after(spl, max(q[j][1], sd)) for e, j in zip(es, ix))


def _pref_at(q: list, t: str, end: str) -> float:
    """t 那天看得到、最近一次申報的特別股（百萬）：有的公司只有年報寫（美國銀行），季報那幾季沿用，超過 400 天的不用；沒有＝0。"""
    v = next((r for r in reversed(q) if r[1] <= t and len(r) > UF.PREF and r[UF.PREF] is not None), None)
    return v[UF.PREF] if v and (_d(end) - _d(v[0])).days <= 400 else 0


def _bvps_at(q: list, sh: list, spl: list, t: str) -> float | None:
    """t 那天拿得到的每股淨值：最新一季的股東權益 ÷ 最新的流通股數（都換算成現在的股數）。"""
    qe = [r for r in q if r[1] <= t and r[7]]
    se = [r for r in sh if r[1] <= t and r[2]]
    if not qe or not se or not UF.fresh([qe[-1]], t) or not UF.fresh([se[-1]], t):
        return None
    eq, n = qe[-1], se[-1]
    shares = n[2] * _split_after(spl, n[1])
    return (eq[7] - _pref_at(q, t, eq[0])) / shares if shares > 0 else None      # 特別股不是普通股東的


def clean_div(divs: list) -> list:
    """Yahoo 的配息有時混進別檔的：BNY 這個代號以前是一檔每月配 0.051 的債券基金，2026-01-20、02-06 兩筆不是這家銀行的。
    金額不到前後一年中位數的五分之一、而且離另一筆不到 30 天（同一家不會這樣配）＝不要。"""
    import statistics as st
    out = []
    for i, (d, a) in enumerate(divs):
        near = [(abs((_d(x[0]) - _d(d)).days), x[1]) for j, x in enumerate(divs) if j != i]
        yr = [v for n, v in near if n <= 400]
        if len(yr) >= 3 and a < 0.2 * st.median(yr) and any(n < 30 and v >= 5 * a for n, v in near):
            continue
        out.append([d, a])
    return out


def _pct_below(xs: list[float], x: float) -> int:
    return round(100 * sum(1 for v in xs if v < x) / len(xs))


def _q(xs: list[float], p: float) -> float:
    s = sorted(xs)
    k = (len(s) - 1) * p
    lo, hi = int(k), min(len(s) - 1, int(k) + 1)
    return s[lo] + (s[hi] - s[lo]) * (k - lo)


def _rev4_at(q: list, t: str) -> float | None:
    """t 那天拿得到的近四季營收（百萬）；公布日不晚於 t 的最後四季、要連續。"""
    ok = [i for i, r in enumerate(q) if r[1] <= t]
    if len(ok) < 4 or not UF.fresh([q[ok[-1]]], t):
        return None
    v = UF.ttm(q, ok[-1], 2)
    return v if v and v > 0 else None


def _sh_at(sh: list, spl: list, t: str) -> float | None:
    """t 那天拿得到的流通股數（百萬股，換算成現在的股數）。"""
    se = [r for r in sh if r[1] <= t and r[2]]
    return se[-1][2] * _split_after(spl, se[-1][1]) if se and UF.fresh([se[-1]], t) else None


def _hist(xs: list[float], now: float, first: str) -> dict:
    return {"n": len(xs), "from": first[:7], "pct": _pct_below(xs, now), "p20": round(_q(xs, .2), 2), "p50": round(_q(xs, .5), 2),
            "p80": round(_q(xs, .8), 2), "lo": round(min(xs), 2), "hi": round(max(xs), 2)}


def fy_now(an: dict | None, qend: str | None) -> dict:
    """分析師預估裡還沒公布的第一個年度（季底差幾天算同一個）；都沒有＝{}。"""
    for k in ("y0", "y1"):
        y = (an or {}).get(k) or {}
        if y.get("end") and _num((y.get("e") or [None])[0]) is not None and not (qend and (_d(y["end"]) - _d(qend)).days <= 20):
            return y
    return {}


def valuation(F: dict, rec: dict, cal: list, px: float | None, an: dict | None = None, fx: float | None = 1.0) -> dict:
    """本益比（股價 ÷ 近四季 EPS）、股價營收比（市值 ÷ 近四季營收）、淨值比、市值、殖利率（近 12 個月配息 ÷ 股價）；
    本益比、淨值比和自己近 5 年每週比，本益比不能比的（虧損、有獲利的不到兩年）改用股價營收比。
    股價是分割還原的，所以公布在分割以前的 EPS、股數都換算成分割後。
    fx＝財報的幣別一單位等於幾美元（Spotify 用歐元記帳；None＝沒有匯率，換算的都不算）。
    an["ks"]＝Yahoo 算好的 [市值, 全部股數, 每股淨值, 近四季 EPS, 本益比, 淨值比]：好幾種股票的公司（Visa）、國外申報的（Spotify、Elbit）用它。"""
    q, sh, sd, by = F.get("q") or [], F.get("sh") or [], F.get("sd") or "", 0
    spl = rec.get("spl") or []
    wk = weekly_px(rec, cal)
    out: dict = {}
    if not wk or px is None:
        return out
    last = wk[-1][0]
    ttm = _ttm_at(q, spl, last, sd)
    bv = _bvps_at(q, sh, spl, last)
    out["ttm"] = _r(ttm, 3)
    n4 = UF.ttm(q, len(q) - 1, 5) if q and UF.fresh(q, last) else None
    if ttm and ttm > 0 and n4 is not None and n4 <= 0:         # 股數一年內多很多的（ARR）：四季 EPS 相加是正的，實際上虧錢
        out["loss"], out["ttm"], ttm = 1, None, 0
    elif ttm and ttm > 0:
        out["pe"] = round(px / ttm, 2)
    ks = list((an or {}).get("ks") or []) + [None] * 6
    yc = ks[0] / 1e8 if _num(ks[0]) and ks[0] > 0 else None
    se = [r for r in sh if r[2] and UF.fresh([r], last)]
    cp = F.get("cap") or []
    if yc and not (se and len(cp) < 2):                        # 封面沒有合計股數的：Yahoo 的市值（好幾種股票合計），沒有才用篩選器的
        out["cap"] = round(yc, 1)
    elif len(cp) > 1 and cp[0] and UF.fresh([[cp[1]]], last):    # 有好幾種股票的公司（Alphabet、波克夏）申報封面沒有合計股數：市值用篩選器的，推到今天
        c0 = next((c for d, c in reversed(wk) if d <= cp[1]), None)
        out["cap"] = round(cp[0] * (px / c0 if c0 else 1), 1)
    elif se:
        out["cap"] = round(px * se[-1][2] * _split_after(spl, se[-1][1]) / 100, 1)       # 億美元（股數是百萬股）
    ye = _num(ks[3])
    if ttm is None and out.get("cap"):                         # 申報沒有整家公司的 EPS（Visa 分好幾種股票、外國公司）
        if n4 is not None and n4 > 0 and fx:
            pe = out["cap"] * 100 / (n4 * fx)
            if ye and ye > 0 and 1 / PE_YTOL < px / ye / pe < PE_YTOL:       # Yahoo 的近四季 EPS 和「市值 ÷ 近四季淨利」差不多才用
                out["ttm"], pe = round(ye, 2), px / ye
            out["pen"], out["pe"] = 1, round(pe, 2)
        elif n4 is not None and n4 <= 0 or n4 is None and ye is not None and ye < 0:
            out["pen"], out["loss"] = 1, 1
    eq = next((r[7] for r in reversed(q[-2:]) if r[7] is not None), None) if q and UF.fresh(q, last) else None
    if eq is not None and eq <= 0 or eq is None and not q and (_num(ks[2]) or 0) < 0:
        out["eqn"] = 1                                         # 股東權益是負的（買回庫藏股或一直虧損）：淨值比、ROE 沒有意義
    elif bv and bv > 0:
        yb = _num(ks[2])
        if yb and yb > 0 and fx == 1.0 and yc and out.get("cap") and abs(out["cap"] / yc - 1) <= 0.02 and yb < bv / PB_TOL \
                and not any(len(r) > UF.PREF and r[UF.PREF] is not None for r in q):
            bv, by = yb, 1                                     # 特別股不在抓的項目裡（摩根大通）：每股淨值用 Yahoo 的，過去的不能比
        out["bvps"] = round(bv, 2)
        out["pb"] = round(px / bv, 2)
    elif eq and out.get("cap") and fx:
        pb, yb = out["cap"] * 100 / (eq * fx), _num(ks[2])
        if yb and yb > 0 and 1 / PE_YTOL < px / yb / pb < PE_YTOL:
            out["bvps"], pb = round(yb, 2), px / yb
        out["pb"] = round(pb, 2)
    rv = _rev4_at(q, last)
    if rv and out.get("cap") and fx and not F.get("nii"):      # 營收是淨利息收入的（房貸不動產投資信託）不算
        out["ps"] = round(out["cap"] * 100 / (rv * fx), 2)
    first = (_d(last) - timedelta(days=PE_YEARS * 365 + 2)).isoformat()
    pes, pbs, mon, pss, psm = [], [], {}, [], {}

    def neg(d: str) -> bool:                                   # 那天看得到的近四季淨利是虧損
        k = max((i for i, r in enumerate(q) if r[1] <= d), default=None)
        n = None if k is None else UF.ttm(q, k, 5)
        return n is not None and n <= 0

    for d, c in wk:
        if d <= first:
            continue
        t = _ttm_at(q, spl, d, sd)
        if t and t > 0 and c / t < PE_MAX and not neg(d):
            pes.append(c / t)
            mon[d[:7]] = round(c / t, 2)
        b = _bvps_at(q, sh, spl, d)
        if b and b > 0:
            pbs.append(c / b)
        n, v = _sh_at(sh, spl, d), _rev4_at(q, d)
        if n and v and fx == 1.0 and len(cp) < 2:              # 只有封面股數完整的公司有過去的市值
            pss.append(c * n / v)
            psm[d[:7]] = round(c * n / v, 2)
    f0 = next((d for d, _ in wk if d > first), last)
    if len(pes) >= PE_MIN_N and out.get("pe") and out["pe"] < PE_MAX and not out.get("pen"):       # pen＝另一種算法，不和自己的過去比
        out["peh"] = _hist(pes, out["pe"], f0)
        out["pem"] = sorted(mon.items())
    elif len(pss) >= PE_MIN_N and out.get("ps"):               # 本益比不能和自己比的：改用股價營收比
        out["psh"], out["psm"] = _hist(pss, out["ps"], f0), sorted(psm.items())
    if len(pbs) >= PE_MIN_N and out.get("pb") and not by:
        out["pbh"] = {"n": len(pbs), "pct": _pct_below(pbs, out["pb"]), "p50": round(_q(pbs, .5), 2)}
    # 殖利率：近 12 個月的配息（Yahoo，分割還原）÷ 股價；每年的配息
    divs = clean_div(rec.get("div") or [])
    c12 = (_d(last) - timedelta(days=365)).isoformat()
    d12 = [a for d, a in divs if d > c12]
    out["div12"] = round(sum(d12), 4)
    out["ndiv"] = len(d12)
    out["yld"] = round(sum(d12) / px, 5) if px else None
    yrs: dict[str, float] = {}
    y0 = int(wk[0][0][:4]) + 1                                 # 每年配息：只列走勢涵蓋整年的年份（第一年只有一部分），今年寫到幾月
    for d, a in divs:
        if int(d[:4]) >= y0:
            yrs[d[:4]] = yrs.get(d[:4], 0.0) + a
    if divs or yrs:
        for y in range(y0, int(last[:4]) + 1):
            yrs.setdefault(str(y), 0.0)
    out["dy"] = [[y, round(v, 4)] for y, v in sorted(yrs.items())]
    out["dym"] = int(last[5:7])
    if "wk" not in rec:
        out["short"] = True                                    # 只有近一年的股價（VER 1 的卡片資料）：自己的歷史還沒有
    # 用分析師這個年度 EPS 預估算的本益比；這個年度的財報已經公布了（AVGO 10 月底結帳）＝看下一個年度
    y0 = fy_now(an, q[-1][0] if q else None)
    e0 = (y0.get("e") or [None])[0]
    if e0 is not None:
        out["fend"] = y0.get("end")
    if e0 and e0 > 0 and fx:
        out["fpe"] = round(px / (e0 * fx), 2)
    elif e0 is not None and e0 <= 0:
        out["fl"] = 1                                          # 分析師估今年度還是虧損
    return out


def fin_view(F: dict | None, rec: dict, cal: list, px: float | None, an: dict | None, src: dict, er: dict | None = None, code: str = "",
             fx: dict | None = None) -> dict | None:
    """→ 卡片的 "fin"：{"g": growth_rows, "v": valuation, "src": {"sec": SEC 資料日, "end": 最新一季季底, "fd": 公布日},
    "peer": 同產業（usfin.peers＋"nm": {代號: 公司名}、"d": GICS 的日期）}；沒有季報＝None。
    er＝財報分頁的那一列（align）；code＝這一檔（同產業表裡自己那一列用卡片上的數字，不會同一張卡寫出兩個）。"""
    F = align(F, er)
    if not F or not F.get("q"):                                # 還沒公布過季報（剛上市）：只有估值那幾格（Yahoo 算好的市值、每股淨值、近四季 EPS）
        v = valuation({}, rec, cal, px, an) if _num(((an or {}).get("ks") or [None])[0]) and (an or {}).get("cur") in (None, "USD") else {}
        return {"g": [], "v": v, "src": {"sec": src.get("sec"), "no": 1}} if v.get("cap") else None
    q = F["q"]
    cu = F.get("cur") or ((an or {}).get("cur") if (an or {}).get("cur") not in (None, "USD") else None)        # 財報不是美元的：匯率（uscard 每天抓）
    rate = 1.0 if not cu or cu == "USD" else _num(((fx or {}).get(cu) or [None, None])[1])
    out = {"g": growth_rows(F, rec.get("spl")), "v": valuation(F, rec, cal, px, an, rate), "src": {"sec": src.get("sec"), "end": q[-1][0], "fd": q[-1][1]}}
    for k in ("cur", "nii"):
        if F.get(k):
            out["src"][k] = F[k]
    if (an or {}).get("cur") not in (None, "USD"):
        out["src"]["cur"] = an["cur"]
    if rate and rate != 1.0:
        out["src"]["fx"] = [((fx or {}).get(cu) or [None])[0], rate]
    y0 = (an or {}).get("y0") or {}
    ly = _num((y0.get("r") or [None] * 5)[4])                   # 分析師寫的去年營收（億） vs 財報那四季合計：差 5% 以上＝口徑不同（扣掉轉付的費用、看預訂金額…）
    if ly and y0.get("end"):
        e = _d(y0["end"]) - timedelta(days=365)
        k = next((i for i, r in enumerate(out["g"]) if abs((_d(r[0]) - e).days) <= 20), None)
        xs = [r[2] for r in out["g"][k - 3:k + 1]] if k is not None and k >= 3 else [None]
        if None not in xs and abs(sum(xs) / ly - 1) > 0.05:
            out["src"]["ra"] = 1
    if F.get("yq"):
        out["src"]["y"] = 1                                    # 最近一季是財報分頁補的、來源是 Yahoo（外國公司、合併後換編號的）
    if F.get("ads"):
        out["src"]["ads"] = F["ads"]
    pr = F.get("peer")
    if pr and pr.get("rows"):
        g, v = out["g"][-1], out["v"]
        own = UF.peer_row(code, {"q": q}, None, None)
        if out["src"].get("nii"):                              # 「營收」是淨利息收入（房貸信託）：利潤率沒有意義，同產業那一列也空著
            own = [None] * 8
            pr = {**pr, "rows": [[*r[:3], None, *r[4:7], None] if r[0] == code else r for r in pr["rows"]]}
        w0 = next((r[1] for r in pr["rows"] if r[0] == code), None)
        ab = sum(1 for r in pr["rows"] if r[0] != code and (r[1] or 0) > (w0 or 0))      # 每週那一份裡，這張表有幾家市值比它大（_peer_sync 換成卡片市值後重排名次用）
        redo = any(e in (F.get("redo") or ()) for e in [r[0] for r in q[-4:]])
        me = (lambda r: [r[0], v.get("cap") or r[1], r[2] if g[3] is None else g[3], own[3] if r[3] is None or redo else r[3], r[4], v.get("pe") or r[5], r[6], own[7] if r[7] is None or redo else r[7]])
        pr = {**pr, "rows": [me(r) if r[0] == code else r for r in (list(r) + [None] * (8 - len(r)) for r in pr["rows"])]}
        nm, oi, pt = {c: _short(n) for c, n in (src.get("names") or {}).items()}, sum(r[3] is not None for r in pr["rows"]), sum(r[7] is not None for r in pr["rows"])
        if pt > oi and (oi < len(pr["rows"]) - 1 or next((r[3] for r in pr["rows"] if r[0] == code), None) is None):
            pr["pt"] = 1                                       # 這個產業多半不申報營業利益（銀行、保險、藥廠）：整欄改比稅前淨利率
        out["peer"] = {**pr, "ab": ab, "zh": ZH.gics(pr["ind"]), "nz": [ZH.gics(k) or k for k in pr.get("near") or []],
                       "nm": {r[0]: ZH.NAME.get(r[0]) or nm.get(r[0]) for r in pr["rows"] if ZH.NAME.get(r[0]) or nm.get(r[0])},
                       "d": src.get("gics"), "d2": src.get("scr")}
    return out


# ── 組起來 ─────────────────────────────────────────────────────────────────────

def order(G: dict) -> list[str]:
    """配置頁的順序：持有中、待買進、這週賣掉的、名單前幾名（手上沒有的，同 cfgpage._qm_cands）。"""
    n = G.get("n") or {}
    out = [r["c"] for r in G["rows"]] + [x["c"] for x in G["todo"]] + [x["c"] for x in G["gone"]]
    have = set(out)
    out += [x["c"] for x in n.get("list") or [] if x["c"] not in have][:FI.US_QM_SHOW]
    seen, res = set(), []
    for c in out:
        if c not in seen:
            seen.add(c)
            res.append(c)
    return res


def who_lines(m: dict | None) -> list[list]:
    """earnus.members 的一家 → [[哪一檔, 占幾 %]]（基金前十大、自家 ETF；比重大的在前，不含「美股強勢品質股」）。"""
    xs = [[str(w[0]), _num(w[1])] for w in (m or {}).get("who") or [] if w[1] is not None]
    return sorted(xs, key=lambda x: -x[1])


def _who_nm(w: str) -> str:
    """「全球AI動力成長指數新臺幣」→「復華全球AI動力成長指數」；ETF 只寫代號的加上名稱。"""
    if w[:2] == "00":
        from .. import etfwatch
        nm = next((r[1] for r in etfwatch.WATCHLIST if r[0] == w), "")
        return f"{w} {nm}".strip()
    return "復華" + w.replace("新臺幣", "").replace("復華", "")


def who_html(m: dict | None, only: bool) -> str:
    """誰持有：基金（月報前十大）與 ETF（每天的持股）各占多少。only＝不是強勢品質股的卡片（整段）；否則接在策略段下面。"""
    xs = who_lines(m)
    if not xs:
        return ""
    li = "".join(f'<tr><td class="l">{_e(_who_nm(w))}</td><td>{_f(v, 2)}%</td></tr>' for w, v in xs)
    tb = (f'<div class="tw"><table class="qt ucqt ucwho"><thead><tr><th class="l">{"基金、ETF" if only else "也拿著它的基金、ETF"}</th><th>占比</th></tr></thead>'
          f"<tbody>{li}</tbody></table></div>")
    if not only:
        return tb
    return (f'<h3>誰持有<span class="sub">{len(xs)} 檔</span></h3>{tb}'
            '<p class="note">基金看月報的前十大（每月更新），ETF 看每天公布的持股。這家公司不在選股名單上，這裡只整理公司資料，不是要買的意思。</p>')


def held_order(who: dict | None, held: dict | None, skip) -> list[str]:
    """基金與 ETF 拿著、不在強勢品質股那一批的：幾檔拿著多的在前，一樣多看比重合計。"""
    S = (held or {}).get("s") or {}
    cs = [c for c in who or {} if c not in skip and c in S and who_lines(who[c])]
    return sorted(cs, key=lambda c: (-len(who_lines(who[c])), -sum(v for _, v in who_lines(who[c])), c))


def build(G: dict, card: dict | None, cash: bool = False, fin: dict | None = None, held: dict | None = None, who: dict | None = None,
          earn: dict | None = None) -> dict | None:
    """→ D.cfg.us.uc；美股強勢品質股沒有在用（判定沒過、還沒有每週紀錄）＝None（配置頁的列照舊連 Yahoo Finance）。
    card＝uscard.load()（沒有＝走勢、分析師兩段寫「還沒有」）；fin＝usfin.load()（沒有＝成長、獲利、估值寫「還沒有」）。
    held＝uscard.load(uscard.HELD)、who＝earnus.members()、earn＝財報分頁的一列列：基金與 ETF 拿著的美股也各有一張卡（docs/lab_uscard80_plan.md），
    接在強勢品質股後面；多一份 "h"＝選股頁那張表與查公司用的 [代號, 公司名, 本業, 收盤, 漲跌 %, 營收年增 %, 獲利年增 % 或「轉盈」這種字, 幾檔拿著]。"""
    if not G.get("on") or not G.get("n"):
        return None
    n, W, nms = G["n"], G.get("W") or {}, G.get("nms") or {}
    card = card or {}
    cal = card.get("cal") or []
    S = card.get("s") or {}
    hold0 = {h["c"]: h for h in n.get("hold") or []}
    W0 = {h["c"]: h for h in [*(W.get("hold") or []), *(W.get("new") or [])]}
    rank = {x["c"]: (i + 1, x.get("rs")) for i, x in enumerate(n.get("list") or [])}
    own = {r["c"] for r in G["rows"]} | {x["c"] for x in G["gone"]}
    intros = CPG._us_intros()
    rows = {r["c"]: r for r in G["rows"]}
    out = {}
    for c in order(G):
        s = S.get(c) or {}
        F = ((fin or {}).get("s") or {}).get(c)
        if s.get("an"):
            s = {**s, "an": fix_fy(s["an"], align(F, (earn or {}).get(c)))}
        cs = s.get("c") if len(s.get("c") or []) == len(cal) else None
        ms = s.get("m") if len(s.get("m") or []) == len(cal) else None
        px, ch = _last_px(cs or [])
        if px is None:                                         # 卡片資料還沒有這一檔：股價用每天的檢查或每週紀錄
            px = _num((W0.get(c) or {}).get("px")) or _num((hold0.get(c) or {}).get("px"))
        nm, what = CPG.us_label(c, nms)
        h0 = hold0.get(c)
        ent = None
        if c in rows and not rows[c].get("new") and h0 and h0.get("ent"):
            ent = [h0["ent"], _num(h0.get("epx"))]
        elif c in rows and rows[c].get("new"):
            ent = [rows[c]["ent"], _num(rows[c].get("epx"))]
        g = next((x for x in G["gone"] if x["c"] == c), None)
        if g and h0 and h0.get("ent"):
            ent = [h0["ent"], _num(h0.get("epx"))]
        x = {"nm": nm, "en": str(nms.get(c) or ""), "what": what,
             "st": cfg_html(c, G, h0, W0.get(c), px, cash, rank.get(c)) + who_html((who or {}).get(c), False),
             "why": why_html(c, n, rank.get(c), c in own),
             "co": co_html(c, intros.get(c.upper(), "")),
             "px": px, "ch": None if ch is None else round(ch, 2), "pd": s.get("at") or (W0.get(c) or {}).get("d") or n.get("d"),
             "an": _an(s.get("an")), "an_at": s.get("an_at"), "ent": ent,
             "out": (g or {}).get("on") or (rows.get(c) or {}).get("sell")}
        if cs:
            x["c"], x["m"] = cs, ms
            vs = s.get("v")
            if vs and len(vs) == len(cal):
                x["v"] = vs
            for k in ("spl", "wk", "hi"):
                if s.get(k):
                    x[k] = s[k]
        try:
            fv = fin_view(F, s, cal, px, s.get("an"), fin or {}, (earn or {}).get(c), c, card.get("fx"))
        except Exception as e:                                 # noqa: BLE001 —— 算不出來只少這三段
            print(f"[美股個股卡] {c} 季報算不出來：{type(e).__name__}: {e}")
            fv = None
        if fv:
            x["fin"] = fv
        ch_ = chips(s.get("an"), cal[-1] if cal else None)
        if ch_:
            x["chip"] = ch_
        met = (n.get("met") or {}).get(c) or []               # 這週的五個條件（順序同 five_rows；強度在第一個）
        try:
            x["sx"] = sx_check((fv or {}).get("g"), {**s, "c": cs or [], "m": ms or []}, cal, _num(met[0]) if met else _rs(fin, c), (fv or {}).get("v"))
        except Exception as e:                                 # noqa: BLE001
            print(f"[美股個股卡] {c} 飆股檢查算不出來：{type(e).__name__}: {e}")
        try:
            x["sum"] = sum_html(x)
        except Exception as e:                                 # noqa: BLE001 —— 算不出來只少這一段
            print(f"[美股個股卡] {c} 重點算不出來：{type(e).__name__}: {e}")
        out[c] = x
    res = {"o": list(out), "cal": cal if any("c" in v for v in out.values()) else [], "d": card.get("d"), "s": out}
    try:
        _add_held(res, held, who, earn, fin, intros)
    except Exception as e:                                     # noqa: BLE001 —— 失敗只少基金與 ETF 拿著的那一批
        print(f"[美股個股卡] 基金與 ETF 持有的那一批算不出來：{type(e).__name__}: {e}")
    _peer_sync(out)
    return res


def _rs(fin: dict | None, c: str) -> float | None:
    """每週算的強度（usfin.strength）；超過兩週沒更新的不用。"""
    r = (fin or {}).get("rs") or {}
    return _num((r.get("s") or {}).get(c)) if r.get("d") and (_d(today_tw().isoformat()) - _d(r["d"])).days <= 14 else None


def _short(n: str) -> str:
    """英文公司名去掉「, Inc.」「Corporation」「(The)」這些，手機那張表才放得下。"""
    s = re.sub(r"Pharmaceuticals?\b", "Pharma", re.sub(r"\s*\(The\)$", "", n or ""))
    for _ in range(3):
        s = re.sub(r",?\s+(Inc\.?|Corp\.?|Corporation|Company|Co\.|Ltd\.?|Limited|plc|PLC|N\.V\.|Holdings?|Group)$", "", s) or s
    return s.rstrip(" ,&") or n


def _peer_sync(S: dict) -> None:
    """同產業表裡的公司自己也有卡片的：用它卡片上的數字（市值、最新一季營收年增、近四季 ROE、本益比），同一家在不同卡片不會寫出兩個。
    沒有卡片的照每週那一份（市值 ÷ 近四季淨利）。近四季虧損的本益比空白。"""
    me, nz = {}, {c: _short(x["nm"]) for c, x in S.items() if x.get("nm") and x["nm"] != c}
    for c, x in S.items():
        f = x.get("fin") or {}
        if f.get("g") and f.get("v"):
            g, v = f["g"][-1], f["v"]
            o = next((r for r in (f.get("peer") or {}).get("rows") or [] if r[0] == c), None)
            me[c] = (v.get("cap"), g[3], g[9], v.get("pe") if not v.get("loss") else 0, o)
    for c0, x in S.items():
        pr = (x.get("fin") or {}).get("peer")
        if not pr:
            continue
        rows = []
        for r in pr["rows"]:
            cap, g, roe, pe, o = me.get(r[0]) or (None,) * 5
            r = [r[0], cap or r[1], r[2] if g is None else g, o[3] if o else r[3], r[4] if roe is None else roe, None if pe == 0 or (pe or 0) > PE_MAX else pe or r[5], r[6], (o[7] if o else r[7]) if len(r) > 7 else None]
            rows.append(r)
        rows.sort(key=lambda r: -(r[1] or 0))
        up = next((i for i, r in enumerate(rows) if r[0] == c0), None)
        rk = max(up + 1, pr["rk"] - pr["ab"] + up) if up is not None and pr.get("rk") and pr.get("ab") is not None else pr.get("rk")
        x["fin"] = {**x["fin"], "peer": {**pr, "rk": rk, "ab": up, "rows": rows, "nm": {**(pr.get("nm") or {}), **{r[0]: nz[r[0]] for r in rows if r[0] in nz}}}}


def _yoy_last(F: dict | None, er: dict, day: str) -> list:
    """[營收年增 %, 獲利年增 % 或字]：和卡片同一季（季報摘要有比財報分頁更新的一季就用新的那一季，例：美光）；停在很久以前的＝空白。"""
    q = (align(F, er) or {}).get("q") or []
    if not UF.fresh(q, day):
        return [None, None]
    g, r = growth_rows({"q": q, "y8": (align(F, er) or {}).get("y8")}), list(q[-1]) + [None] * (11 - len(q[-1]))
    p, t = EU.ni_yoy(r[5], r[9])
    return [None if g[-1][3] is None else round(g[-1][3] * 100, 1), p if p is not None else t]


def _add_held(res: dict, held: dict | None, who: dict | None, earn: dict | None, fin: dict | None, intros: dict) -> None:
    """基金與 ETF 拿著的那一批加進 res（"o"、"s"、"h"）。兩批的日期軸可能差一天（各自抓），不一樣的那一批自己帶 "cal"。"""
    out, cal, S = res["s"], (held or {}).get("cal") or [], (held or {}).get("s") or {}
    FS, h = (fin or {}).get("s") or {}, []
    for c in [*out, *held_order(who, held, out)]:
        er = (earn or {}).get(c) or {}
        if c not in out:
            if c not in FS and not er.get("in") and not ((S[c].get("an") or {}).get("y0")):   # 沒有財報也沒有分析師預估＝ETF，不做卡
                continue
            s = {**S[c], "an": fix_fy(S[c].get("an"), align(FS.get(c), er))}
            cs = s.get("c") if len(s.get("c") or []) == len(cal) else None
            ms = s.get("m") if len(s.get("m") or []) == len(cal) else None
            px, ch = _last_px(cs or [])
            if px is None:
                continue
            nm, what = CPG.us_label(c, {c: who[c].get("n")})
            x = {"nm": nm, "en": str(who[c].get("n") or ""), "what": what, "hd": 1, "st": who_html(who[c], True), "why": "",
                 "co": co_html(c, intros.get(c.upper(), "")), "px": px, "ch": None if ch is None else round(ch, 2), "pd": s.get("at") or held.get("d"),
                 "an": _an(s.get("an")), "an_at": s.get("an_at"), "ent": None, "out": None, "c": cs, "m": ms}
            if len(s.get("v") or []) == len(cal):
                x["v"] = s["v"]
            x.update({k: s[k] for k in ("spl", "wk", "hi") if s.get(k)})
            if cal != res["cal"]:
                x["cal"] = cal
            try:
                x["fin"] = fin_view(FS.get(c), s, cal, px, s.get("an"), fin or {}, er, c, (held or {}).get("fx"))
            except Exception as e:                             # noqa: BLE001
                print(f"[美股個股卡] {c} 季報算不出來：{type(e).__name__}: {e}")
            ch_ = chips(s.get("an"), cal[-1] if cal else None)
            if ch_:
                x["chip"] = ch_
            x = {k: v for k, v in x.items() if v is not None}
            x["sx"] = sx_check((x.get("fin") or {}).get("g"), {**s, "c": cs or [], "m": ms or []}, cal, _rs(fin, c), (x.get("fin") or {}).get("v"))
            x["sum"] = sum_html(x)
            out[c] = x
            res["o"].append(c)
        n = len(who_lines((who or {}).get(c)))
        if n:
            x = out[c]
            h.append([c, x["nm"], x["what"], x["px"], x.get("ch"), *_yoy_last(FS.get(c), er, x.get("pd") or res["d"]), n])
    if h:
        res["h"] = sorted(h, key=lambda r: -r[7])              # 穩定排序：同樣幾檔拿著的照比重
    res["nm"] = {c: out[c]["nm"] for c in res["o"] if c not in {r[0] for r in h}}       # 查公司要的名稱（不在 h 裡的）


JS = r"""
/* ---------- 美股個股卡（uscardpage.py；docs/lab_cfg_v2_plan.md 第 3.3 節）：配置頁美股列點了打開，網址 #us=代號。
   配置、為什麼選它、公司三段是 Python 組好的；走勢、分析師兩段在這裡畫。用同一個右側面板（#dv；電腦右側、手機全螢幕）。 ---------- */
const UCD=(((D.pick||{}).us||{}).uc)||((CFG.us||{}).uc)||null;
/* 每一檔的卡片資料分十六份 x9uc-{0..f}.json（page.uc_split；和台股走勢 x9s-* 同一個分法 serK）：頁面只留順序 o、日期 cal、版本 v、
   基金與 ETF 拿著的那張表 h，開哪一檔才下載那一份。舊頁面或交易計畫那一份還內嵌 s 的，照舊直接用。 */
const UCFULL=!!(UCD&&UCD.s),UCSH={};
function ucSt(c){return (UCSH[serK(c)]||{}).st||'idle';}
function ucLoad(c){const k=serK(c);if(UCSH[k]&&UCSH[k].st!=='err')return UCSH[k].p;const z=UCSH[k]={st:'loading'};
  return z.p=fetch(`x9uc-${k}.json?v=`+encodeURIComponent(UCD.v||'')).then(r=>{if(!r.ok)throw new Error('HTTP '+r.status);return r.json();})
    .then(j=>{UCD.s=Object.assign(UCD.s||{},j.s||{});z.st='ok';},e=>{z.st='err';throw e;});}
function ucOn(){return !!(UCD&&(UCD.o||[]).length);}
function ucGet(c){return ((UCD||{}).s||{})[c];}
function ucHas(c){return ucOn()&&(UCFULL?!!ucGet(c):(UCD.o||[]).includes(c));}
function ucCal(S){return S.cal||UCD.cal||[];}
function ucOpen(c){if(!ucHas(c))return false;if(!$('#dv').hidden&&/^#us=/.test(location.hash)){history.replaceState(null,'','#us='+encodeURIComponent(c));ucRender(c);return true;}
  PUSHED=true;location.hash='us='+encodeURIComponent(c);return true;}
function ucCur(){return decodeURIComponent((location.hash.match(/^#us=(.+)$/)||[])[1]||'');}
function ucStep(d){if(!ucOn())return;const o=UCD.o||[],i=o.indexOf(ucCur()),t=o[i+d];if(i>=0&&t)ucOpen(t);}
function ucMd(d){return d?`${+d.slice(5,7)}/${+d.slice(8,10)}`:'—';}
function ucPx(x){return x==null?'—':x.toLocaleString('en-US',{minimumFractionDigits:2,maximumFractionDigits:2});}
function ucWait(c){const dv=$('#dv'),pane=isPane();dv.classList.toggle('pane',pane);document.body.classList.toggle('pane',pane);dv.hidden=false;lockBody(!pane);
  $('#dvin').innerHTML=`<div class=dvh><div class=dvt><div class=ttl><b>${esc(c)}</b></div><a class=x id=x title="關閉（Esc）">×</a></div></div>`+
    `<section class=csec><div class=ld>${ucSt(c)==='err'?'個股卡資料暫時無法載入　<a id=ucerr>重試</a>':'個股卡載入中…'}</div></section>`;
  $('#x').onclick=closeStock;const rb=$('#ucerr');if(rb)rb.onclick=()=>{delete UCSH[serK(c)];ucRender(c);};}
function ucRender(c,keep){if(!ucOn()){hideStock();return;}
  if(!ucHas(c)){hideStock();return;}
  if(!ucGet(c)&&ucSt(c)!=='ok'){ucWait(c);if(ucSt(c)!=='err')ucLoad(c).then(()=>{if(ucCur()===c)ucRender(c,keep);},()=>{if(ucCur()===c)ucWait(c);});return;}
  const S=ucGet(c);if(!S){hideStock();return;}
  const dv=$('#dv'),pane=isPane(),st0=keep?dv.scrollTop:0;
  dv.classList.toggle('pane',pane);document.body.classList.toggle('pane',pane);dv.hidden=false;lockBody(!pane);
  const o=UCD.o||[],i=o.indexOf(c),pv=i>0,nx=i>=0&&i<o.length-1;
  /* 台美同一組頁籤、同一個順序（docs/lab_stock_page_plan.md 第 4.1 節；台股個股卡 page.renderStock）：策略 → 重點 → 走勢 → 為什麼選它（＋飆股體質檢查）→
     成長 → 獲利 → 估值 → 同產業 → 籌碼 → 分析師 → 公司 */
  const secs=[['uc-st','策略'],...(S.sum?[['uc-sum','重點']]:[]),['uc-px','走勢'],['uc-why','為什麼選它'],['uc-gr','成長'],['uc-pf','獲利'],['uc-val','估值'],['uc-ind','同產業'],['uc-ch','籌碼'],['uc-an','分析師'],['uc-co','公司']];
  if(S.hd)secs.forEach(x=>{if(x[0]==='uc-st')x[1]='誰持有';if(x[0]==='uc-why')x[1]='體質檢查';});   /* 基金與 ETF 拿著的（不在選股名單上） */
  const sub=[`${i+1}／${o.length}`,c].concat(S.what?[S.what]:[]);
  let h=`<div class=dvh><div class=dvt><a class="nv${pv?'':' off'}" id=pv title="上一檔（←）">‹</a>`+
   `<div class=ttl><b>${esc(S.nm)}</b><span class="cd uccd">${sub.map(esc).join(' · ')}</span></div>`+
   `<div class=pxw><b>${ucPx(S.px)}</b>${S.ch!=null?ucSg(S.ch,2):''}</div><a class="nv${nx?'':' off'}" id=nx title="下一檔（→）">›</a><a class=x id=x title="關閉（Esc）">×</a></div>`+
   `<nav class=cnav>${secs.map(([id,t])=>`<a data-cto=${id}>${t}</a>`).join('')}</nav></div>`;
  h+=eqRepLine('us:'+c,S.nm)+`<section class="csec uc" id=uc-st>${S.st}</section>`+(S.sum?`<section class="csec uc" id=uc-sum>${S.sum}</section>`:'');
  const ta=ucTa(S);
  h+=`<section class="csec uc" id=uc-px>${ucPxSec(c,S)}</section>`+(ta?`<section class="csec uc" id=uc-ta>${ta}</section>`:'')+`<section class="csec uc" id=uc-why>${S.why}<div id=uc-sx>${ucSx(S)}</div></section><section class="csec uc" id=uc-gr>${ucGr(S)}</section>`;
  h+=`<section class="csec uc" id=uc-pf>${ucPf(S)}</section><section class="csec uc" id=uc-val>${ucVal(S)}</section>`;
  h+=`<section class="csec uc" id=uc-ind>${ucInd(c,S)}</section><section class="csec uc" id=uc-ch>${ucCh(S)}</section><section class="csec uc" id=uc-an>${ucAn(c,S)}</section>`;
  h+=`<section class="csec uc" id=uc-co>${S.co}</section>`;
  $('#dvin').innerHTML=h;dv.scrollTop=st0;
  $('#x').onclick=closeStock;$('#pv').onclick=()=>ucStep(-1);$('#nx').onclick=()=>ucStep(1);
  $$('#dvin [data-cto]').forEach(a=>a.onclick=()=>{const t=document.getElementById(a.dataset.cto);if(t)dv.scrollTo({top:dv.scrollTop+t.getBoundingClientRect().top-dv.getBoundingClientRect().top-$('#dvin .dvh').offsetHeight+2,behavior:'smooth'});});
  $$('#dvin [data-ucrg]').forEach(b=>b.onclick=()=>{if(b.disabled)return;UCRG=b.dataset.ucrg;$$('#dvin [data-ucrg]').forEach(x=>x.classList.toggle('on',x===b));ucDraw(S);});
  ucDraw(S);cspy();}
/* 走勢：6 個月、1 年＝每天（收盤、50 日線、成交量）；3 年、5 年＝每週一點（更早的每週點＋近一年每天併成每週，那週最後一個交易日的收盤）。
   52 週高點（橫虛線）、買進點 ▲、賣出點 ▼；游標移上去看那天（那週）的數字 */
const UCRGS=[['6m','6 個月',183],['1y','1 年',365],['3y','3 年',1096],['5y','5 年',1828]];
let UCRG='1y';
function ucDay(d){return Date.UTC(+d.slice(0,4),+d.slice(5,7)-1,+d.slice(8,10));}
function ucIso(t){return new Date(t).toISOString().slice(0,10);}
function ucMon(d){const t=ucDay(d);return ucIso(t-((new Date(t).getUTCDay()+6)%7)*864e5);}
function ucDt(d){return d?`${d.slice(0,4)}/${+d.slice(5,7)}/${+d.slice(8,10)}`:'—';}
function ucSeries(S,rg){const cal=ucCal(S),R=UCRGS.find(x=>x[0]===rg)||UCRGS[1],last=cal[cal.length-1]||'',st=last?ucIso(ucDay(last)-R[2]*864e5):'';
  const P={d:[],c:[],m:[],v:[],wk:R[2]>365};
  if(!P.wk){cal.forEach((d,i)=>{if(d<=st||S.c[i]==null)return;P.d.push(d);P.c.push(S.c[i]);P.m.push(S.m?S.m[i]:null);P.v.push(S.v?S.v[i]:null);});return P;}
  const W=new Map();(S.wk||[]).forEach(w=>W.set(ucMon(w[0]),[w[0],w[1],w[2]]));
  cal.forEach((d,i)=>{if(S.c[i]==null)return;const k=ucMon(d),v=S.v?S.v[i]:null,o=W.get(k);
    if(!o)W.set(k,[d,S.c[i],v]);else if(o[0]<d){o[0]=d;o[1]=S.c[i];o[2]=o[2]==null||v==null?null:o[2]+v;}});
  [...W.keys()].sort().forEach(k=>{const o=W.get(k);if(o[0]<=st)return;P.d.push(o[0]);P.c.push(o[1]);P.m.push(null);P.v.push(o[2]);});
  return P;}
function ucIdx(P,d){if(!d)return -1;if(P.wk){const k=ucMon(d);return P.d.findIndex(x=>ucMon(x)===k);}return P.d.indexOf(d);}
function ucPxSec(c,S){if(!S.c)return `<h3>走勢</h3><p class=st>走勢資料還沒有（每天美股收盤後更新）。</p>`;
  const lw=!!S.wk;if(!lw&&(UCRG==='3y'||UCRG==='5y'))UCRG='1y';
  const bt=UCRGS.map(([k,t])=>`<button type=button data-ucrg=${k} class="${k===UCRG?'on':''}"${!lw&&(k==='3y'||k==='5y')?' disabled title="更早的走勢還沒有（每天美股收盤後更新）"':''}>${t}</button>`).join('');
  return `<h3>走勢<span class=sub>${ucMd(ucCal(S).slice(-1)[0])} 收盤</span></h3><div class=ucrg role=group aria-label="期間">${bt}</div><div class=ucw id=ucw></div><div id=uclg></div>`;}
function ucDraw(S){const w=$('#ucw');if(!w||!S.c)return;const W=Math.max(280,Math.floor($('#dvin').clientWidth-32));
  const P=ucSeries(S,UCRG);if(!P.d.length){w.innerHTML='<p class=st>這段期間沒有股價。</p>';$('#uclg').innerHTML='';return;}
  w.innerHTML=ucSvg(S,P,W)+'<div class=uctip id=uctip hidden></div>';
  const first=P.d[0],last=P.d[P.d.length-1],hasM=P.m.some(v=>v!=null),hasV=P.v.some(v=>v!=null);
  const lg=`<div class=lg><span><i style="background:#2563c9"></i>收盤</span>`+(hasM?`<span><i class=ucdsh></i>50 日線</span>`:'')+
    (S.hi?`<span><i class=uchi></i>52 週高點 ${ucPx(S.hi[1])}（${ucMd(S.hi[0])}）</span>`:'')+
    (hasV?`<span><i style="background:#9aa5b1"></i>${P.wk?'每週':'每天'}成交量</span>`:'')+
    (S.ent&&S.ent[0]>=first?`<span><b class=up>▲</b>${ucMd(S.ent[0])} 買進</span>`:'')+(S.out&&S.out<=last&&S.out>=first?`<span><b class=dn>▼</b>${ucMd(S.out)} 賣出</span>`:'')+`</div>`;
  const sp=(S.spl||[]).filter(x=>x[0]>first);
  $('#uclg').innerHTML=lg+(sp.length?`<p class=note>這段期間有分割（${sp.map(x=>`${ucDt(x[0])} 一股變 ${x[1]} 股`).join('、')}），之前的股價已經換算成分割後的價格。</p>`:'');
  ucBind(S,P);}
function ucSvg(S,P,W){const n=P.d.length,pl=6,pr=48,pt=10,ph=196,hasV=P.v.some(v=>v!=null),vg=hasV?10:0,vh=hasV?46:0,HH=ph+vg+vh+20;
  const vs=[...P.c,...P.m].filter(v=>v!=null);if(S.ent&&S.ent[1]!=null&&S.ent[0]>=P.d[0])vs.push(S.ent[1]);if(S.hi)vs.push(S.hi[1]);
  let lo=Math.min(...vs),hi=Math.max(...vs);const pad=(hi-lo)*.06||hi*.05;lo-=pad;hi+=pad;
  const x=i=>pl+(W-pl-pr)*(n>1?i/(n-1):.5),y=v=>pt+(ph-pt)*(1-(v-lo)/(hi-lo));
  const st=(()=>{const r=(hi-lo)/4,p=Math.pow(10,Math.floor(Math.log10(r))),m=r/p;return (m<1.5?1:m<3?2:m<7?5:10)*p;})();
  let s='';for(let t=Math.ceil(lo/st)*st;t<=hi;t+=st){const yy=y(t).toFixed(1);
    s+=`<line x1=${pl} x2=${W-pr} y1=${yy} y2=${yy} stroke="#e3e7ec"/><text x=${W-pr+6} y=${(+yy+4).toFixed(0)} font-size=11 fill="#727e8c">${t.toLocaleString('en-US',{maximumFractionDigits:st<1?2:0})}</text>`;}
  const lab=(i,t)=>`<text x=${x(i).toFixed(1)} y=${HH-5} font-size=11 fill="#727e8c" text-anchor=middle>${t}</text>`;
  const lx=(i,t)=>lab(i,t).replace(/x=[\d.]+/,`x=${Math.max(t.length>4?24:14,Math.min(W-pr+8,x(i))).toFixed(1)}`);   /* 最左邊的年份不要被切掉 */
  if(!P.wk){let pm='';const ev=n>160?3:1;P.d.forEach((d,i)=>{const m=+d.slice(5,7);if(d.slice(0,7)===pm)return;pm=d.slice(0,7);
      if(i>4&&i<n-6&&(m-1)%ev===0)s+=lx(i,m===1?`${d.slice(0,4)} 年`:`${m} 月`);});}
  else{let py='';P.d.forEach((d,i)=>{const yr=d.slice(0,4);if(yr===py)return;py=yr;if(i>2&&i<n-4)s+=lab(i,yr);});}
  const path=a=>{let p='',up=false;a.forEach((v,i)=>{if(v==null){up=false;return;}p+=`${up?'L':'M'}${x(i).toFixed(1)},${y(v).toFixed(1)}`;up=true;});return p;};
  if(S.hi){const yy=y(S.hi[1]).toFixed(1);s+=`<line class=uchl x1=${pl} x2=${W-pr} y1=${yy} y2=${yy} stroke="#727e8c" stroke-width=1 stroke-dasharray="2 3"/>`;}
  if(P.m.some(v=>v!=null))s+=`<path d="${path(P.m)}" fill=none stroke="#f59e0b" stroke-width=1.5 stroke-dasharray="4 3"/>`;
  s+=`<path d="${path(P.c)}" fill=none stroke="#2563c9" stroke-width=${P.wk?1.5:1.8} />`;
  s+=`<circle cx=${x(n-1).toFixed(1)} cy=${y(P.c[n-1]).toFixed(1)} r=3 fill="#2563c9"/>`;
  if(hasV){const vm=Math.max(...P.v.filter(v=>v!=null),1),y0=ph+vg+vh,bw=Math.max(1,(W-pl-pr)/Math.max(1,n)*.7);
    P.v.forEach((v,i)=>{if(v==null)return;const h=Math.max(.5,v/vm*vh),upd=i===0||P.c[i]>=P.c[i-1];
      s+=`<rect x=${(x(i)-bw/2).toFixed(1)} y=${(y0-h).toFixed(1)} width=${bw.toFixed(1)} height=${h.toFixed(1)} fill="${upd?'#d33a34':'#1f9d57'}" fill-opacity=.45 />`;});}
  const tri=(d,v,up)=>{const i=ucIdx(P,d);if(i<0)return '';const xx=x(i),yy=y(v!=null&&!P.wk?v:P.c[i]);if(!isFinite(yy))return '';
    return up?`<path d="M${xx.toFixed(1)},${(yy+4).toFixed(1)}l-5,9h10z" fill="#d33a34"/>`:`<path d="M${xx.toFixed(1)},${(yy-4).toFixed(1)}l-5,-9h10z" fill="#1f9d57"/>`;};
  if(S.ent)s+=tri(S.ent[0],S.ent[1],true);
  if(S.out)s+=tri(S.out,null,false);
  return `<svg width=${W} height=${HH} viewBox="0 0 ${W} ${HH}" data-pl=${pl} data-pr=${pr}>${s}<line class=uccx x1=0 x2=0 y1=${pt} y2=${ph+vg+vh} stroke="#9aa5b1" stroke-dasharray="2 2" visibility=hidden /></svg>`;}
function ucBind(S,P){const w=$('#ucw');if(!w)return;const sv=w.querySelector('svg'),tip=$('#uctip');if(!sv||!tip)return;const cx=sv.querySelector('.uccx');
  const n=P.d.length,pl=+sv.dataset.pl,pr=+sv.dataset.pr,W=+sv.getAttribute('width');
  const show=ev=>{const r=sv.getBoundingClientRect(),px=(ev.touches?ev.touches[0].clientX:ev.clientX)-r.left;
    let i=Math.round((px-pl)/(W-pl-pr)*(n-1));i=Math.max(0,Math.min(n-1,i));
    const xx=pl+(W-pl-pr)*(n>1?i/(n-1):.5);cx.setAttribute('x1',xx);cx.setAttribute('x2',xx);cx.setAttribute('visibility','visible');
    const m=P.m[i],v=P.v[i];tip.innerHTML=`<b>${P.wk?ucDt(P.d[i])+' 那週':mdw(P.d[i])}</b><div>收盤 ${ucPx(P.c[i])}</div>`+
      (m!=null?`<div>50 日線 ${ucPx(m)}（收盤${P.c[i]>=m?'高':'低'} ${Math.abs(P.c[i]/m*100-100).toFixed(1)}%）</div>`:'')+
      (v!=null?`<div>${P.wk?'那週':''}成交 ${f(v/10,0)} 萬股</div>`:'');
    tip.hidden=false;const tw=tip.offsetWidth;tip.style.left=Math.max(0,Math.min(W-tw,xx+(xx>W/2?-tw-8:8)))+'px';};
  const hide=()=>{tip.hidden=true;cx.setAttribute('visibility','hidden');};
  sv.addEventListener('mousemove',show);sv.addEventListener('mouseleave',hide);sv.addEventListener('touchstart',show,{passive:true});sv.addEventListener('touchmove',show,{passive:true});}
/* 成長、獲利、估值（SEC 季報＋股價；uscardpage.fin_view 算好的數字） */
function ucQ(e){return `${e.slice(2,4)}/${+e.slice(5,7)}`;}
function ucWd(){const w=Math.max(260,Math.floor($('#dvin').clientWidth-32));return {w,w2:isPane()||w>700?Math.floor((w-12)/2):w};}
const UCUR={USD:'美元',EUR:'歐元',GBP:'英鎊',CNY:'人民幣',JPY:'日圓',CAD:'加幣',CHF:'瑞士法郎',DKK:'丹麥克朗',TWD:'台幣'};
function ucCu(S){const k=((S.fin||{}).src||{}).cur||(S.an||{}).cur||'USD';return UCUR[k]||k;}
function ucYi(v){return v==null?'—':f(v,v>=100?0:v>=10?1:2)+' 億';}
function ucNg(v,d=2){return f(v,d).replace(/^-/,'−');}   /* 負號和 pctT 同一種 */
function ucPc(v,d=1){return v==null?'—':ucNg(v*100,d)+'%';}
function ucYoY(v){return v==null?'':`年增 ${pctT(v*100,0)}`;}
function ucFinNo(t,S){return `<h3>${t}</h3><p class=st>${S&&S.hd?'還沒有這家公司的季報（剛上市，或不在美國申報季報的外國公司）。':'季報還沒有（每週六更新）。'}</p>`;}
function ucFinSub(F){return `${F.src.y?'Yahoo Finance':'SEC 季報'}・最新一季到 ${ucDt(F.src.end)}（${ucMd(F.src.fd)} 公布）`;}
/* 去年同一季的營收後來重編過 1% 以上：那一季的利潤率不拿來比（Python 的 same_ly） */
function ucSame(l,r){return l[3]==null||!l[2]||!r[2]||l[3]<=-1||Math.abs(l[2]/(1+l[3])/r[2]-1)<=0.01;}
/* 沒有每季 EPS 的公司看淨利：[[淨利（億）, 年增]]，Python 的 ni_rows 同一個算法 */
function ucNi(g){if(g.some(r=>r[7]!=null)||!g.some(r=>r[6]!=null&&r[2]!=null))return null;
  const ni=g.map(r=>r[6]==null||r[2]==null?null:r[6]*r[2]);
  return g.map((r,i)=>{let p=null;for(let j=i-1;j>=0;j--){const n=(Date.parse(r[0])-Date.parse(g[j][0]))/864e5;if(n>=350&&n<=380){p=ni[j];break;}}return [ni[i],ni[i]!=null&&p>0?ni[i]/p-1:null];});}
function ucGr(S){const F=S.fin;if(!F||!F.g.length)return ucFinNo('成長',S);
  const {w2}=ucWd(),g=F.g,L=g.map(r=>ucQ(r[0])),l=g[g.length-1],n2=(k,m=2)=>g.filter(r=>r[k]!=null).length>=m,mx=Math.max(...g.map(r=>r[2]||0)),dg=v=>Math.abs(v)>=100?0:mx<10?2:1;   /* 兩點以上才畫線；小公司的營收寫兩位小數 */
  const l0=g.find(r=>{const n=(Date.parse(l[0])-Date.parse(r[0]))/864e5;return n>=350&&n<=380;}),ln0=l0&&l0[7]!=null&&l0[7]<=0?'去年同季虧損':'';
  /* 近四季合計；去年那四季用每一季財報自己寫的去年同季（重編過、賣掉業務的公司兩邊才是同一個口徑：APP 是 +58%，不是 +38%） */
  const q4=g.slice(-4),c4=q4.length===4&&q4.every(r=>r[2]!=null)&&Date.parse(q4[3][0])-Date.parse(q4[0][0])<300*864e5;
  const r4=[c4?q4.reduce((t,r)=>t+r[2],0):null,c4&&q4.every(r=>r[3]!=null&&r[3]>-1)?q4.reduce((t,r)=>t+r[2]/(1+r[3]),0):null],cu=ucCu(S);
  const re=g.some((r,i)=>r[3]!=null&&g.slice(0,i).some(p=>{const n=(Date.parse(r[0])-Date.parse(p[0]))/864e5;return n>=350&&n<=380&&p[2]>0&&Math.abs((r[2]/p[2]-1)-r[3])>0.03;}));
  const gp=g.filter((r,i)=>i&&Date.parse(r[0])-Date.parse(g[i-1][0])>120*864e5).map(r=>r[0]);   /* 和前一根隔超過一季的 */
  const N=ucNi(g),ln=N&&N[N.length-1];
  let h=`<h3>成長<span class=sub>${esc(ucFinSub(F))}</span></h3><div class="kpis kps k3">`+
    kp('最新一季營收','',ucYi(l[2]),ucYoY(l[3]),cls(l[3]))+(ln?kp('最新一季淨利','',ln[0]==null?'—':ucYi(ln[0]),ln[0]!=null&&ln[0]<=0?'虧損':ucYoY(ln[1]),cls(ln[1])):kp('最新一季 EPS','',l[7]==null?'—':ucNg(l[7],2),l[7]!=null&&l[7]<=0?'虧損':l[8]==null?ln0:ucYoY(l[8]),cls(l[8])))+
    kp('近四季營收','',ucYi(r4[0]),r4[0]!=null&&r4[1]?`比前四季 ${pctT((r4[0]/r4[1]-1)*100,0)}`:'',r4[0]!=null&&r4[1]?cls(r4[0]-r4[1]):'')+`</div>`;
  if(g.length<2)return h+`<p class=note>這家公司不在美國申報季報，只有最近一季。</p>`;
  h+=`<div class=cgrid style="margin-top:10px">`;
  h+=`<div class=cbox><h4>季營收（億${cu}）${n2(3)?'・年增':''}</h4>${svgBars(g.map(r=>r[2]),L,{W:w2,H:120,col:()=>'#8fa6c8',fmt:v=>ucNg(v,dg(v)),al:'季營收'})}`+
    (n2(3)?`${svgLines([{v:g.map(r=>r[3]==null?null:Math.min(300,r[3]*100)),c:'#2563c9',n:'營收年增'}],L,{W:w2,H:100,zero:1,fmt:v=>ucNg(v,0)+'%'})}${lg([['#2563c9',`營收年增（比去年同一季${g.some(r=>r[3]>3)?'；上限 300%':''}）`]])}`:'')+`</div>`;
  if(g.some(r=>r[7]!=null))h+=`<div class=cbox><h4>單季 EPS（${cu}）${n2(8,4)?'・年增':''}</h4>${svgBars(g.map(r=>r[7]),L,{W:w2,H:120,fmt:v=>ucNg(v,2),al:'單季 EPS'})}`+
    (!n2(8,4)?`<p class=st>${g.length>4&&g.slice(0,-4).some(r=>r[7]!=null&&r[7]<=0)?'去年同一季多半是虧損，年增不能算。':'能算年增的季還太少。'}</p></div>`:`${svgLines([{v:g.map(r=>r[8]==null?null:Math.max(-100,Math.min(300,r[8]*100))),c:'#d33a34',n:'EPS 年增'}],L,{W:w2,H:100,zero:1,fmt:v=>ucNg(v,0)+'%'})}${lg([['#d33a34','EPS 年增（上限 300%；去年同一季虧損的不算）']])}</div>`);
  if(N){const ny=N.filter(r=>r[1]!=null).length>1;h+=`<div class=cbox><h4>季淨利（億${cu}）${ny?'・年增':''}</h4>${svgBars(N.map(r=>r[0]),L,{W:w2,H:120,fmt:v=>ucNg(v,dg(v)),al:'季淨利'})}`+
    (ny?`${svgLines([{v:N.map(r=>r[1]==null?null:Math.max(-100,Math.min(300,r[1]*100))),c:'#d33a34',n:'淨利年增'}],L,{W:w2,H:100,zero:1,fmt:v=>ucNg(v,0)+'%'})}${lg([['#d33a34',`淨利年增（比去年同一季${N.some(r=>r[1]>3)?'；上限 300%':''}）`]])}`:'')+`</div>`;}
  h+=`</div>`;
  const mc=ucMs(g);
  h+=`<details class=mr><summary>近 ${g.length} 季明細</summary><div class=tw><table class=qt><thead><tr><th>季底</th><th>營收（億${cu}）</th><th>年增</th>${mc.map(x=>`<th>${x[1]}</th>`).join('')}<th>${N?'淨利（億）':'EPS'}</th><th>${N?'淨利年增':'EPS 年增'}</th></tr></thead><tbody>`+
    g.map((r,i)=>N?[...r.slice(0,7),...N[i],...r.slice(9)]:r).reverse().map(r=>`<tr><td>${ucDt(r[0])}</td><td>${r[2]==null?'—':f(r[2],r[2]>=100?0:2)}</td><td>${r[3]==null?'—':pctT(r[3]*100,1)}</td>${mc.map(x=>`<td>${ucPc(r[x[0]])}</td>`).join('')}<td>${r[7]==null?'—':ucNg(r[7],2)}</td><td>${r[8]==null?'—':pctT(r[8]*100,0)}</td></tr>`).join('')+
    `</tbody></table></div></details><p class=note>單季數字；第四季＝全年減前三季（EPS 可能和公司公布的差一點）。季底照公司自己的會計年度。${F.src.ads?`在美國掛牌的一股等於 ${F.src.ads} 股普通股，EPS 已經換算好。`:''}${gp.length?`中間少了 ${gp.map(ucDt).join('、')} 之前的季報，圖上那兩根不是連續的兩季。`:''}${re?'去年的營收後來重編過（賣掉業務、改會計方法）：年增用重編後的比，和圖上兩根相除不一樣。':''}</p>`;
  if(F.src.nii)h+=`<p class=note>這家公司的「營收」是淨利息收入（利息收入減利息支出），手上債券的賺賠不在裡面，所以不算淨利率。</p>`;
  if(F.src.cur)h+=`<p class=note>這家公司用${cu}記帳，營收、EPS 都是${cu}，股價是美元。</p>`;
  if(!g.some(r=>r[7]!=null))h+=`<p class=note>資料來源沒有這家公司每一季的 EPS（在國外申報，或分成好幾種股票的公司），改看淨利。</p>`;
  return h;}
/* 這家公司有哪幾種利潤率：沒有的（銀行沒有毛利、藥廠不申報營業利益）不列；沒有營益率的改列稅前淨利率 */
function ucMs(g){const n=k=>g.filter(r=>r[k]!=null).length,op=n(5)>=n(10)/2&&n(5)?5:10;
  return [[4,'毛利率','#a16207'],[op,op===5?'營益率':'稅前淨利率','#2563c9'],[6,'淨利率','#d33a34']].filter(x=>n(x[0]));}
function ucPf(S){const F=S.fin;if(!F||!F.g.length)return ucFinNo('獲利',S);
  if(F.g.length<2)return `<h3>獲利</h3><p class=st>只有最近一季的營收與淨利，算不出三率和近四季 ROE。</p>`;
  const {w2}=ucWd(),g=F.g,L=g.map(r=>ucQ(r[0])),l=g[g.length-1],lr=[...g].reverse().find(r=>r[9]!=null);
  const ms=ucMs(g).map(x=>[x[0],x[2],x[1]]),V=F.v||{},ne=V.eqn&&l[9]==null,pv=k=>{const r=g.length>4?g[g.length-5]:null;return r&&r[k]!=null&&l[k]!=null&&(Date.parse(l[0])-Date.parse(r[0]))/864e5<381&&ucSame(l,r)?`去年同季 ${ucPc(r[k],r[k]<=-0.1?0:1)}`:'最新一季';};
  let h=`<h3>獲利<span class=sub>${ms.length?ms.map(m=>m[2]).join('、')+'、':''}近四季 ROE</span></h3><div class="kpis kps ${ms.length===3?'k4':ms.length===2?'k3':''}">`+
    ms.map(([k,,t])=>kp(t,'',ucPc(l[k]),pv(k))).join('')+kp('近四季 ROE','',ne||!lr?'—':ucPc(lr[9]),ne?'股東權益是負的':lr&&lr!==l?`到 ${ucDt(lr[0])}`:'淨利 ÷ 股東權益')+`</div>`;
  h+=`<div class=cgrid style="margin-top:10px">`+(ms.length?`<div class=cbox><h4>${ms.map(m=>m[2]).join('・')}（單季）</h4>${svgLines(ms.map(([k,c,n])=>({v:g.map(r=>r[k]==null?null:r[k]*100),c,n})),L,{W:w2,H:140,zero:1,fmt:v=>ucNg(v,0)+'%'})}${lg(ms.map(([,c,t])=>[c,t]))}</div>`:'')+(g.filter(r=>r[9]!=null).length>1?
    `<div class=cbox><h4>近四季 ROE</h4>${svgLines([{v:g.map(r=>r[9]==null?null:r[9]*100),c:'#d33a34',n:'ROE'}],L,{W:w2,H:140,zero:1,fmt:v=>ucNg(v,0)+'%'})}${lg([['#d33a34','近四季淨利 ÷ 期初期末股東權益的平均']])}</div>`:'')+`</div>`;
  if(!ms.some(m=>m[0]===4)&&ms.length)h+=`<p class=note>${F.src.y?'資料來源沒有這家公司的毛利':'這家公司的季報沒有列毛利'}${ms.some(m=>m[0]===10)?'與營業利益（銀行、保險、藥廠常這樣），改看稅前淨利率':''}。</p>`;
  else if(ms.some(m=>m[0]===10))h+=`<p class=note>這家公司的季報沒有列營業利益，改看稅前淨利率（扣稅以前的淨利 ÷ 營收）。</p>`;
  if(lr&&lr[9]>1)h+=`<p class=note>ROE 超過 100%＝一年賺的比股東權益還多：可能是賺得多，也可能是公司一直買回股票、股東權益變小。</p>`;
  return h;}
function ucSpan(h){return h.n>=234?'近 5 年':`能比的 ${Math.max(2,Math.round(h.n/52))} 年裡`;}   /* 上市不滿五年、中間有虧損的寫能比的年數 */
function ucSg(v,d=0){return sgn(v,d,'%').replace('>-','>−');}
function ucCmp(n,v){return Math.abs(v)<0.5?`和${n}差不多`:`比${n} ${ucSg(v)}`;}
/* 和自己近 5 年比的那一條：nm＝本益比／股價營收比，v＝現在幾倍，h＝_hist，u＝一倍等於多少股價，pm＝每月 */
function ucBand(nm,v,h,u,px,pm,tail){const a=h.p20*u,b=h.p80*u,m=h.p50*u,lo=Math.min(a,px)*0.85,hi=Math.max(b,px)*1.1,pos=x=>Math.max(0,Math.min(100,(x-lo)/(hi-lo)*100));
  let s=`<div class=colead style="margin-top:10px">${nm} ${f(v,1)} 倍，${ucSpan(h)}有 ${h.pct}% 的日子比現在低${h.pct>=80?'（偏貴）':h.pct<=20?'（偏便宜）':''}。</div>`+
    `<div class=vband><div class=bg></div><div class=bd style="left:${pos(a)}%;width:${Math.max(1,pos(b)-pos(a))}%"></div><div class=md style="left:${pos(m)}%"></div><div class=now style="left:${pos(px)}%" title="現價 ${ucPx(px)}"></div></div>`+
    `<div class=vlab><span>${ucPx(lo)}</span><span>現價 ${ucPx(px)}</span><span>${ucPx(hi)}</span></div>`+
    `<p class=st style="margin-top:6px">${ucSpan(h)}有 6 成的日子${nm}在 ${f(h.p20,1)}～${f(h.p80,1)} 倍（中間 ${f(h.p50,1)} 倍；最低 ${f(h.lo,1)}、最高 ${f(h.hi,1)}），換成股價是 <b>${ucPx(a)}</b>～<b>${ucPx(b)}</b>（中間 ${ucPx(m)}）。${tail}</p>`;
  if((pm||[]).length>=12){const {w}=ucWd(),L=pm.map(x=>`${x[0].slice(2,4)}/${+x[0].slice(5,7)}`),k=pm.length;
    s+=`<div class=cbox style="margin-top:10px"><h4>${nm}（每月）</h4>${svgLines([{v:pm.map(x=>x[1]),c:'#2563c9',n:nm},{v:Array(k).fill(h.p20),c:'#9aa5b1',n:'6 成的日子以內',dash:1,w:1},{v:Array(k).fill(h.p80),c:'#9aa5b1',n:'6 成的日子以內',dash:1,w:1}],L,{W:w,H:130,fmt:v=>f(v,h.p80<10?1:0)+' 倍'})}${lg([['#2563c9',nm],['#9aa5b1','6 成的日子在兩條虛線之間',1]])}</div>`;}
  return s;}
function ucVal(S){const F=S.fin;if(!F)return ucFinNo('估值',S);const V=F.v||{},px=S.px,src=F.src||{};let h=`<h3>估值${V.peh||V.psh||V.pbh?'<span class=sub>和自己近 5 年比</span>':''}</h3>`;
  const loss=V.loss||V.ttm!=null&&V.ttm<=0,fy=V.fend?`${+V.fend.slice(0,4)} 年${+V.fend.slice(5,7)!==12?` ${+V.fend.slice(5,7)} 月為止的年度`:''}`:'今年';
  h+=`<div class="kpis kps k3">`+kp('本益比','',loss?'虧損':V.pe==null?'—':V.pe>300?'300 倍以上':f(V.pe,1)+' 倍',V.ttm!=null?`EPS ${ucNg(V.ttm,2)}${src.cur?' 美元':''}`:'')+
    kp('預估本益比','',V.fpe!=null?(V.fpe>300?'300 倍以上':f(V.fpe,1)+' 倍'):V.fl?'還是虧損':'—',V.fend?`用 ${+V.fend.slice(0,4)} 年預估`:'沒有預估')+
    kp('股價營收比','',V.ps==null?'—':f(V.ps,1)+' 倍',V.ps==null?(src.nii?'不適用':''):'市值 ÷ 營收')+
    kp('淨值比','',V.pb==null?(V.eqn?'淨值是負的':'—'):f(V.pb,1)+' 倍',V.bvps!=null?`每股淨值 ${f(V.bvps,2)}`:'')+
    kp('殖利率','',V.ndiv?ucPc(V.yld,2):'沒有配息',V.ndiv?`一年 ${f(V.div12,2)} 美元`:'近 12 個月')+
    kp('市值','',V.cap==null?'—':V.cap>=1e4?f(V.cap/1e4,2)+' 兆美元':f(V.cap,V.cap>=100?0:1)+' 億美元','')+`</div>`;
  const ph=V.peh,sh=V.psh;
  if(ph&&V.pe!=null)h+=ucBand('本益比',V.pe,ph,V.ttm,px,V.pem,`獲利變了，這個位置也會跟著變。`);
  else{if(loss)h+=`<p class=ucl>近四季是虧損，本益比不能用${sh?'，改看股價營收比（市值是一年營收的幾倍）':''}。</p>`;
    else if(V.pe>300)h+=`<p class=ucl>本益比超過 300 倍，太高、沒有參考價值${sh?'，改看股價營收比（市值是一年營收的幾倍）':''}。</p>`;
    else if(V.pe==null)h+=`<p class=st>近四季的獲利不齊，算不出本益比。</p>`;
    else if(sh)h+=`<p class=st>能比的本益比不到兩年，不和自己的過去比，改看股價營收比（市值是一年營收的幾倍）。</p>`;
    else if(V.pen)h+=`<p class=st>${F.g.length<6?'這家公司不在美國申報季報，只有近五季的數字':'申報裡沒有整家公司過去每一季的股數或 EPS'}，沒有和自己的過去比。</p>`;
    else h+=`<p class=st>能比的本益比不到兩年，沒有和自己的過去比。</p>`;
    if(sh&&V.ps)h+=ucBand('股價營收比',V.ps,sh,px/V.ps,px,V.psm,`營收變了，這個位置也會跟著變。`);}
  if(V.pbh&&V.pb!=null)h+=`<p class=ucl>淨值比 ${f(V.pb,1)} 倍，${ucSpan(V.pbh)}有 ${V.pbh.pct}% 的日子比現在低（中間 ${f(V.pbh.p50,1)} 倍）。</p>`;
  if(V.eqn)h+=`<p class=note>股東權益是負的，淨值比和 ROE 不能算。</p>`;
  if(V.ttm!=null||V.ps!=null)h+=`<p class=note>本益比＝股價 ÷ 近四季 EPS${V.ps!=null?'；股價營收比＝市值 ÷ 近四季營收':''}；殖利率看近 12 個月的配息。</p>`;
  if(V.fpe!=null)h+=`<p class=note>預估本益比用分析師對 ${fy}的 EPS 預估算；分析師的 EPS 多半扣掉一次性的項目，和上面的本益比不完全能比。</p>`;
  if(src.fx)h+=`<p class=note>財報用${ucCu(S)}記帳，用 ${ucMd(src.fx[0])} 的匯率（1 ${ucCu(S)}＝${f(src.fx[1],4)} 美元）換算。</p>`;
  const dy=(V.dy||[]).slice(-6),cy=ucCal(S).slice(-1)[0];if(dy.some(x=>x[1]>0))h+=`<p class=st>每年配息（美元／股）：${dy.map(([y,v])=>`${y}${cy&&y===cy.slice(0,4)?`（到 ${ucMd(cy)}）`:''} <b>${f(v,2)}</b>`).join('　')}</p>`;
  if(V.short)h+=`<p class=note>更早的股價還沒有（每天美股收盤後更新），本益比先只和近一年比。</p>`;
  return h;}
/* 飆股檢查＋技術面（uscardpage.sx_check 算好的）、同產業（usfin.peers）、籌碼（Yahoo：做空、持股、內部人） */
function ucMark(v,t){return `<span class=${v===true?'ok':v===false?'no':'na'}>${v===true?(t?'✓ 符合':'✓'):v===false?'✗':'—'}</span>`;}
function ucSx(S){const X=S.sx;if(!X)return `<h4 class=sh>飆股體質檢查</h4><p class=st>資料還沒有。</p>`;
  const ck=X.ck||[],tt=X.tt||[],T=X.tech||{},tok=tt.filter(x=>x[1]===true).length,tno=tt.filter(x=>x[1]===false).length,tn=tt.filter(x=>x[1]!=null).length;
  const rows=ck.concat(tt.length?[['tt',`趨勢樣板 8 項都符合（${tok}／8）`,tno?false:(tn===8?true:null)]]:[]);
  const kn=rows.filter(r=>r[2]!=null),na=rows.filter(r=>r[2]==null),ok=kn.filter(r=>r[2]===true).length;
  if(kn.length<3)return `<h4 class=sh>飆股體質檢查<span class=sub>資料還不夠</span></h4><p class=st>上市太短，或沒有過去幾季的財報，${rows.length} 個條件只算得出 ${kn.length} 個，先不列。</p>`;
  let h=`<h4 class=sh>飆股體質檢查<span class=sub>${kn.length?`${kn.length} 項裡符合 ${ok} 項`:'資料還不夠'}</span></h4>`+(kn.length?`<div class=tw><table class=chkt><thead><tr><th class=l>條件</th><th>這檔</th></tr></thead><tbody>`+
    kn.map(r=>`<tr><td class=l>${esc(r[1])}</td><td>${ucMark(r[2],1)}</td></tr>`).join('')+`</tbody></table></div>`:'')+
    (na.length?`<p class=st>資料不夠、沒有算的：${na.map(r=>esc(r[1])).join('；')}。</p>`:'');
  if(tt.length)h+=`<details class=mr><summary>趨勢樣板 8 項明細（${tok}／8）</summary><ul class=chk>${tt.map(x=>`<li>${ucMark(x[1])}<span>${esc(x[0])}</span><span></span></li>`).join('')}</ul></details>`;
  return h+`<p class=note>條件照《超級績效》（Minervini）找飆股看的：獲利與營收高成長而且在加速、毛利率變好、股價在長期上升趨勢、強度高。季報用 SEC 的數字；強度每週算一次，看近一年的漲幅勝過幾 % 的美股（上市不滿一年的沒有）。</p>`;}
/* 技術面（和台股個股卡一樣放在走勢後面；數字是 uscardpage.sx_check 算好的 tech） */
function ucTa(S){const T=((S.sx||{}).tech)||{};if(T.px==null)return '';let h='';
  {const dd=a=>a==null?'—':`${ucPx(a)}<span class=st>（收盤${T.px>=a?'高':'低'} ${f(Math.abs(T.px/a*100-100),1)}%）</span>`;
    h+=`<h3>技術面</h3><div class=tw><table class="qt ucqt"><tbody>`+[['20 日線',T.m20],['50 日線',T.m50],['150 日線',T.m150],['200 日線',T.m200]].filter(x=>x[1]!=null).map(([n,v])=>`<tr><td class=l>${n}</td><td>${dd(v)}</td></tr>`).join('')+
      (T.hi!=null?`<tr><td class=l>52 週高點</td><td>${ucPx(T.hi)}<span class=st>（收盤低 ${f(Math.max(0,100-T.px/T.hi*100),1)}%）</span></td></tr>`:'')+
      (T.lo!=null?`<tr><td class=l>52 週最低收盤</td><td>${ucPx(T.lo)}<span class=st>（收盤高 ${f(T.px/T.lo*100-100,1)}%）</span></td></tr>`:'')+
      (T.rs!=null?`<tr><td class=l>強度</td><td>${f(T.rs,0)}<span class=st>（近一年漲幅勝過 ${f(T.rs,0)}% 的美股）</span></td></tr>`:'')+`</tbody></table></div>`;
    const m=[T.m20,T.m50,T.m150,T.m200],bull=m.every(v=>v!=null)&&T.px>T.m20&&T.m20>T.m50&&T.m50>T.m150&&T.m150>T.m200;
    if(T.m50d)h+=`<p class=note>50 日線把配息加回去算（和選股頁「跌破 50 日線」同一條），其他幾條用當天的收盤價，兩種差了一次以上的配息。</p>`;
    h+=`<p class=st>${m.some(v=>v==null)?'上市還不到 200 個交易日，長一點的均線還沒有。':bull?'均線多頭排列：收盤高於 20 日線，20、50、150、200 日線由上到下排好。':'均線沒有完整的多頭排列（收盤、20、50、150、200 日線由上到下）。'}</p>`;}
  return h;}
function ucInd(c,S){const P=(S.fin||{}).peer;if(!P)return `<h3>同產業</h3><p class=st>${S.fin?'這家公司不在 S&amp;P 500／400／600 裡，沒有同產業的分類可以比。':S.hd?'還沒有這家公司的季報，不能和同產業比。':'季報還沒有（每週六更新）。'}</p>`;
  const pc=v=>v==null?'—':Math.abs(v)<0.005?'0%':pctT(v*100,0),mk=P.pt?7:3,mg=P.rows.filter(r=>r[mk]!=null).length*2>=P.rows.length,near=P.nz||[];   /* 一半以上的公司沒有利潤率（房貸信託）：不列那一欄 */
  let h=`<h3>同產業<span class=sub>${esc(P.zh||P.ind)}</span></h3><p class=st>${P.x?`這家公司不在 S&amp;P 1500 裡，產業照它的業務歸。`:''}${near.length?`這個產業的公司很少，和鄰近的${near.map(esc).join('、')}放在一起，一共有 ${P.n} 家，`:`S&amp;P 1500 裡這個產業有 ${P.n-(P.nx||0)} 家${P.nx>(P.x?1:0)?`，加上不在裡面、這裡有卡片的 ${P.nx} 家，一共 ${P.n} 家`:P.nx?`，加上它一共 ${P.n} 家`:''}，`}${esc(S.nm||c)}${/[\x20-\x7e]$/.test(S.nm||c)?' ':''}市值排第 ${P.rk}；下面是市值最接近的幾家。</p>`;
  h+=`<div class=tw><table class="qt ucpeer"><thead><tr><th class=l>公司</th><th>市值<span>億美元</span></th><th>營收年增</th>${mg?`<th>${P.pt?'稅前<span>淨利率</span>':'營益率'}</th>`:''}<th>ROE</th><th>本益比</th><th>近一年<span>股價</span></th></tr></thead><tbody>`+
    P.rows.map(r=>`<tr${r[0]===c?' class=ucme':''}><td class=l><b>${esc(r[0])}</b>${P.nm&&P.nm[r[0]]?`<span class=st>${esc(P.nm[r[0]])}</span>`:''}</td><td>${r[1]==null?'—':f(r[1],r[1]>=100?0:1)}</td><td>${pc(r[2])}</td>${mg?`<td>${ucPc(r[mk])}</td>`:''}<td>${ucPc(r[4],0)}</td><td>${r[5]==null?'—':f(r[5],1)}</td><td>${pc(r[6])}</td></tr>`).join('')+`</tbody></table></div>`;
  return h+`<p class=note>營收年增＝最新一季比去年同一季；${!mg?'':P.pt?'稅前淨利率＝近四季稅前淨利 ÷ 營收（這個產業多半不申報營業利益）；':'營益率＝近四季營業利益 ÷ 營收；'}ROE＝近四季；「—」是那家公司沒有列這個數字、去年的財報重編過，或虧損、股東權益是負的算不出來；本益比：這裡有卡片的公司用卡片上的，其他＝市值 ÷ 近四季淨利（虧損、超過 300 倍的不寫）${P.d2?`，市值算到 ${ucMd(P.d2)}`:''}。產業分類是維基百科上 S&amp;P 500／400／600 成分股表的 GICS 細產業（${esc(P.ind)}${P.d?`；${ucMd(P.d)} 抓的`:''}）。</p>`;}
function ucCh(S){const C=S.chip;if(!C)return `<h3>籌碼</h3><p class=st>資料還沒有（每天美股收盤後更新）。</p>`;
  const sh=C.sh,mh=C.mh,ns=C.ns,tx=C.tx||[],w=v=>f(v/1e4,v>=1e6?0:1)+' 萬股';
  let h=`<h3>籌碼<span class=sub>Yahoo Finance</span></h3><div class="kpis kps k4">`+
    kp('做空占流通股','',sh&&sh[0]!=null?ucPc(sh[0],1):'—',sh&&sh[1]!=null?`回補要 ${f(sh[1],1)} 天`:'')+
    kp('做空股數','',sh&&sh[2]!=null?w(sh[2]):'—',sh&&sh[2]!=null&&sh[3]?`比上個月 ${pctT((sh[2]/sh[3]-1)*100,0)}`:'')+
    kp('法人持股','',mh&&mh[1]!=null?ucPc(mh[1],1):'—',mh&&mh[2]?`${f(mh[2],0)} 家`:'')+
    kp('內部人持股','',mh&&mh[0]!=null?ucPc(mh[0],1):'—','董事、主管、大股東')+`</div>`;
  if(sh&&sh[4])h+=`<p class=st>做空資料到 ${ucDt(sh[4])}（每月公布兩次）；回補要幾天＝做空股數 ÷ 平常一天的成交量。</p>`;
  if(C.shx)h+=`<p class=st>${C.shx==='old'?'Yahoo 這家公司的做空資料停住了，不寫。':'Yahoo 給的做空股數不是這檔普通股的（公司另外有特別股），不寫。'}</p>`;
  if(mh&&mh[1]!=null&&mh[1]>1)h+=`<p class=note>法人持股超過 100%：借出去放空的股票，被別的法人買走後又算一次。</p>`;
  if(ns&&(ns[1]||ns[3]))h+=`<p class=ucl>內部人近 ${ns[0]==='6m'?'6 個月':esc(ns[0])}：取得 ${ns[1]==null?'—':f(ns[1],0)} 筆、${ns[2]==null?'—':w(ns[2])}（含執行選擇權、公司給股），賣出 ${ns[3]==null?'—':f(ns[3],0)} 筆、${ns[4]==null?'—':w(ns[4])}`+
    (ns[5]!=null?`；淨${ns[5]>=0?'增加':'減少'} ${w(Math.abs(ns[5]))}${ns[6]!=null&&Math.abs(ns[6])>=0.0005?`（內部人持股的 ${ucPc(Math.abs(ns[6]),1)}）`:''}`:'')+`。</p>`;
  if(tx.length)h+=`<details class=mr><summary>最近的內部人交易（${tx.length} 筆）</summary><div class=tw><table class="qt ucpeer uctx"><thead><tr><th>日期</th><th class=l>誰</th><th class="l ucdk">內容</th><th>股數</th><th>金額<span>萬美元</span></th></tr></thead><tbody>`+
    tx.map(r=>`<tr><td>${ucMd(r[0])}</td><td class=l>${esc(r[1])}<span class=st>${esc(r[2])}</span><span class="ucmb">${esc(r[3])}</span></td><td class="l ucdk">${esc(r[3])}</td><td>${r[4]==null?'—':f(r[4],0)}</td><td>${r[5]?f(r[5]/1e4,1):'—'}</td></tr>`).join('')+`</tbody></table></div></details>`;
  return h;}
/* 分析師（Yahoo Finance）：今年、明年 EPS 預估與 90 天前、營收預估、分析師的價位（引述分析師的數字，附 Yahoo 的來源連結）、評等、財報日 */
function ucAn(c,S){const A=S.an,src=`https://finance.yahoo.com/quote/${encodeURIComponent(c.replace(/[./]/g,'-'))}/analysis/`;
  if(!A)return `<h3>分析師</h3><p class=st>分析師資料還沒有（每天美股收盤後更新）。</p>`;
  const fy=y=>{if(!y||!y.end)return '';const m=+y.end.slice(5,7),yr=+y.end.slice(0,4);return m===12?`${yr} 年`:`到 ${yr} 年 ${m} 月的年度`;};
  const L=[];
  [['y0',null],['y1','y0']].forEach(([k,pk])=>{const y=A[k];if(!y||!y.e||y.e[0]==null)return;const e=y.e[0],nn=y.e[1],ya=y.e[2],t=y.t90;
    let s=`${fy(y)} EPS 預估 <b>${ucNg(e,2)}</b>（${nn?nn+' 位':''}`;
    const p=[];if(t!=null&&t!==0&&Math.abs(e-t)/Math.abs(t)>=0.005)p.push(`90 天前 ${ucNg(t,2)}，<span class=${e>t?'up':'dn'}>${e>t?'上修':'下修'}</span>`);
    else if(t)p.push('和 90 天前差不多');
    const yl=pk?'前一年':'去年';
    if(ya!=null&&ya>0)p.push(e<0?`${yl}賺錢、轉虧`:ucCmp(yl,(e/ya-1)*100));
    else if(ya!=null&&ya<0)p.push(e>=0?`${yl}虧損、轉盈`:e>ya?'虧損縮小':'虧損擴大');
    s+=(nn&&p.length?'；':'')+p.join('；')+'）';
    if(y.r&&y.r[0]!=null)s+=`<div class=st>營收預估 ${f(y.r[0],y.r[0]>=100?0:1)} 億${ucCu(S)}${y.r[1]?`（${ucCmp(yl,(y.r[0]/y.r[1]-1)*100)}）`:''}</div>`;
    L.push(`<p class=ucl>${s}</p>`);});
  if(((S.fin||{}).src||{}).ra)L.push(`<p class=note>分析師看的營收和上面財報的營收算法不同（例如扣掉轉付出去的費用、看預訂金額、不含已經賣掉的業務），兩邊的金額不能直接比。</p>`);
  const tp=A.tp;if(tp&&(tp[1]!=null||tp[0]!=null)){const v=tp[1]!=null?tp[1]:tp[0],pr=S.px?(v/S.px-1)*100:null;
    L.push(`<p class=ucl>目標價 <b>${ucPx(v)}</b>${pr!=null?`，比現價${pr>=0?'高':'低'} ${f(Math.abs(pr),1)}%`:''}（${A.n?A.n+' 位分析師的':''}${tp[1]!=null?'中位數':'平均'}）`+
      (tp[2]!=null&&tp[3]!=null?`<span class="st ucb">最高 ${ucPx(tp[2])}、最低 ${ucPx(tp[3])}</span>`:'')+`</p>`);}
  const rc=A.rc;if(rc&&rc.some(v=>v)){const nm=['強力看好','看好','中立','看淡','強力看淡'];
    L.push(`<p class=st>評等：${rc.map((v,i)=>v?`${nm[i]} ${v}`:'').filter(Boolean).join('、')}</p>`);}
  const ud=A.ud||[];if(ud.length){const AC={up:'調升',down:'調降',init:'首次給評等',main:'維持',reit:'維持'};
    L.push(`<p class=ucl>最近的評等調整</p><ul class=ucud>`+ud.slice(0,6).map(r=>{const g=r[2]==='up'||r[2]==='down'?`${esc(r[3])} 改成 ${esc(r[4])}`:esc(r[4]);
      const tp=r[5]&&r[6]&&r[5]!==r[6]?`，目標價 ${ucPx(r[5])} 調到 ${ucPx(r[6])}`:r[6]?`，目標價 ${ucPx(r[6])}`:'';
      return `<li>${ucMd(r[0])} ${esc(r[1])}：${AC[r[2]]||esc(r[2])}${/^[\x20-\x7e]/.test(g)?' ':''}${g}${tp}</li>`;}).join('')+`</ul>`);}
  const eh=(A.eh||[]).filter(r=>r[1]!=null);if(eh.length)L.push(`<p class=ucl>近 ${eh.length} 季 EPS：實際和預估<span class=st>（公司調整後的 EPS，和成長段的 SEC 數字算法不同）</span></p><div class=tw><table class="qt ucqt"><thead><tr><th>季底</th><th>實際</th><th>預估</th><th>超出</th></tr></thead><tbody>`+
    eh.slice().reverse().map(r=>`<tr><td>${ucDt(r[0])}</td><td>${r[1]==null?'—':ucNg(r[1],2)}</td><td>${r[2]==null?'—':ucNg(r[2],2)}</td><td>${r[1]!=null&&r[2]?ucSg((r[1]-r[2])/Math.abs(r[2])*100):'—'}</td></tr>`).join('')+`</tbody></table></div>`);
  const ed=A.ed||[],last=ucCal(S).slice(-1)[0]||'';
  if(ed.length){const d0=ed[0],d1=ed[ed.length-1];
    if(d1<=last)L.push(`<p class=ucl>上次財報 ${mdw(d1)}（下次的日期還沒公布）</p>`);
    else L.push(`<p class=ucl>下次財報 <b>${ed.length>1?`${ucMd(d0)}～${ucMd(d1)}`:mdw(d0)}</b>${A.ede?'（公司還沒公布，Yahoo 估的日期）':''}</p>`);}
  return `<h3>分析師<span class=sub><a href="${src}" target=_blank rel=noopener>Yahoo Finance</a>${S.an_at?`・${ucMd(S.an_at)} 收盤後`:''}</span></h3>${L.join('')||'<p class=st>沒有分析師的預估。</p>'}`;}
/* 選股頁・美股最下面：基金與 ETF 拿著的美股（UCD.h＝[代號, 公司名, 本業, 收盤, 漲跌 %, 營收年增 %, 獲利年增 % 或字, 幾檔拿著]）；查公司也用這一份 */
let UCHA=false;
function ucIx(){return ucOn()?(UCD.h||[]).map(r=>[r[0],r[1],'us']).concat((UCD.o||[]).filter(c=>!(UCD.h||[]).some(r=>r[0]===c)).map(c=>[c,(UCD.nm||{})[c]||c,'us'])):[];}
function ucHeld(){const H=ucOn()?UCD.h||[]:[];if(!H.length)return '';const N=12,p=(v,d)=>v==null?'—':typeof v==='string'?`<span class="${v==='轉盈'?'up':'dn'}">${esc(v)}</span>`:`<span class="${cls(v)}">${pctT(v,Math.abs(v)>=1000?0:d)}</span>`;
  return `<section class=sec id=pk-us-h data-nav="持有的美股"><h2 class=cfh>基金與 ETF 拿著的美股<span class=sub>${H.length} 家・點公司看個股卡</span></h2>`+
    `<div class=tw><table class="qt uchd"><thead><tr><th class=l>公司</th><th>收盤</th><th>營收年增</th><th>獲利年增</th><th>幾檔</th></tr></thead><tbody>`+
    H.map((r,i)=>`<tr${i>=N&&!UCHA?' hidden':''}><td class=l><a href="#us=${encodeURIComponent(r[0])}" data-us="${esc(r[0])}"><b>${esc(r[1])}</b></a> <span class=cd>${esc(r[0])}</span>${r[2]?`<span class=st>${esc(r[2])}</span>`:''}</td><td>${ucPx(r[3])}<span class=st>${r[4]==null?'':p(r[4],2)}</span></td><td>${p(r[5],1)}</td><td>${p(r[6],1)}</td><td>${r[7]}</td></tr>`).join('')+
    `</tbody></table></div>${H.length>N&&!UCHA?`<a class=sxall id=ucha>顯示全部 ${H.length} 家</a>`:''}`+
    `<p class=note>復華基金月報的前十大與復華 ETF 每天公布的持股；營收、獲利＝最近一季比去年同一季。幾檔＝有幾檔基金、ETF 拿著。只是持股資料，不是要買的名單。</p></section>`;}
function ucHeldOn(){const a=$('#ucha');if(a)a.onclick=()=>{UCHA=true;$$('#pk-us-h tr[hidden]').forEach(t=>{t.hidden=false;});a.remove();};}
/* 配置頁美股列、名單、接下來的買賣裡的股票名：點了開卡片（data-us） */
document.addEventListener('click',e=>{if(e.defaultPrevented)return;const a=e.target.closest&&e.target.closest('[data-us]');if(!a||!ucOn())return;
  if(ucOpen(a.dataset.us))e.preventDefault();});
window.addEventListener('hashchange',()=>{const c=ucCur();if(c)ucRender(c);});
let UCR=0;addEventListener('resize',()=>{clearTimeout(UCR);UCR=setTimeout(()=>{const c=ucCur();if(c&&!$('#dv').hidden)ucRender(c,true);},250);});
"""

CSS = r"""
/* 美股個股卡（uscardpage.py） */
.csec.uc h3 .sub a{color:var(--acc)}
.ucl{margin:4px 0;font-size:14px;line-height:1.7}.ucl b{font-weight:700}.ucl .ucb{display:block;line-height:1.5}
.uclk{display:flex;flex-wrap:wrap;gap:6px 18px;margin:8px 0 0;font-size:13.5px}.uclk a{color:var(--acc)}
.ucfv{border-collapse:collapse;font-size:13.5px;min-width:0}
.ucfv th{font-weight:600;color:var(--ink2);font-size:12px;padding:4px 10px 4px 0;text-align:left;white-space:nowrap}
.ucfv th span{display:block;font-weight:400;color:var(--mut)}
.ucfv td{padding:5px 10px 5px 0;border-top:1px solid var(--line);text-align:left;white-space:nowrap;font-variant-numeric:tabular-nums}
.ucfv td.l{white-space:normal}.ucfv td.l b{font-weight:600;margin-right:6px}.ucfv td.l span{font-size:12px;color:var(--mut);white-space:nowrap}
.ucfv i{font-style:normal;font-weight:700;margin-right:5px}.ucfv i.ucok{color:var(--loss)}.ucfv i.ucno{color:var(--gain)}
.ucw{position:relative;margin-top:4px}
.uctip{position:absolute;top:4px;background:var(--ink);color:var(--bg);font-size:12px;line-height:1.5;padding:5px 8px;border-radius:6px;pointer-events:none;white-space:nowrap;z-index:2}
.lg .ucdsh{width:16px;height:0;border-top:2px dashed var(--amber);background:none}
.lg .uchi{width:16px;height:0;border-top:1px dashed var(--mut);background:none}
.csec.uc .ucgb{display:grid;grid-template-columns:1fr 1fr;gap:10px;margin:10px 0 6px}
.ucg{border:1px solid var(--line);border-radius:10px;padding:8px 12px;background:var(--card)}.ucg h4{margin:0 0 4px;font-size:13px}.ucg.g h4{color:var(--up)}.ucg.w h4{color:var(--ink2)}
.ucg ul{margin:0;padding-left:16px;font-size:13.5px;line-height:1.65}.ucg p{margin:0}
@media (max-width:560px){.csec.uc .ucgb{grid-template-columns:1fr}.csec.uc .kps.k3 .kp>b{font-size:14px}}
.dvt .ttl .cd.uccd{white-space:normal;display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical}
.ucrg{display:flex;gap:6px;margin:2px 0 6px}
.csec.uc .kps.k4{grid-template-columns:repeat(4,minmax(0,1fr))}
.uch4{font-size:13.5px;margin:14px 0 4px;color:var(--ink2)}
.ucud{margin:2px 0 8px;padding-left:18px;font-size:13.5px;line-height:1.7}
.qt.ucqt{width:auto;min-width:0}
.qt.ucpeer th span{display:block;font-weight:400;color:var(--mut);font-size:11px}
.qt.ucpeer td.l .st{display:block;font-size:11.5px;white-space:normal;max-width:15em}
.qt tr.ucme td{background:var(--hlcol)}
.qt.uchd td .st{display:block;font-size:11.5px;white-space:normal}.qt.uchd td.l .st{max-width:24em}
@media (max-width:560px){.qt.uchd td,.qt.uchd th{padding:6px 3px;font-size:12px}.qt.uchd td .st{font-size:11px}.qt.uchd td.l{white-space:normal}.qt.uchd td.l .st{max-width:10.5em}}
@media (max-width:640px){.csec.uc .kps.k4{grid-template-columns:repeat(2,minmax(0,1fr))}}
.qt.uctx .ucmb{display:none}
@media (max-width:560px){.qt.ucpeer td,.qt.ucpeer th{padding:5px 3px;font-size:12px}.qt.ucpeer td.l .st{max-width:7em;font-size:11px;overflow-wrap:break-word}
.qt.uctx .ucdk{display:none}.qt.uctx .ucmb{display:block;font-size:12px;white-space:normal;margin-top:2px}.qt.uctx td.l{white-space:normal}}
.ucrg button{font:inherit;font-size:12.5px;padding:3px 10px;border-radius:999px;border:1px solid var(--line);background:var(--card);color:var(--ink2);cursor:pointer}
.ucrg button.on{background:var(--ink);color:var(--bg);border-color:var(--ink)}
.ucrg button:disabled{opacity:.4;cursor:default}
"""
