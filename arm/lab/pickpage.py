"""選股頁（x9.html 的「選股」身分：台股｜美股｜個股；docs/lab_pick_page_plan.md）。

使用者 2026-10-28：「你的投資組合太不成熟了，幫我重新設計直接把配置那頁拿掉，然後把現有的選股策略做好妥善的規劃呈現出來單獨一頁，
我要分成台股跟美股，有不同策略建議進場的時程行事曆…本來的配置回測那些丟到研究紀錄裡面」。
- 每個市場同一個骨架（2026-11-11，docs/lab_stock_page_plan.md 第 4.1 節）：成績單 → 這週要做的事 → 進場行事曆（pickcal 的事件；
  月曆與接下來在瀏覽器畫）→ 每條策略一張卡（同一個模板，Python 組好的 HTML）→ 其他策略（收起）。
- 每條策略自己一份錢：卡片寫同時幾檔、每檔多少，不寫占全部資金幾 %（投資組合層級的比例、警訊換現金在研究紀錄・交易計畫）。
- 只整理既有的資料（advice、新飆股那本帳、美股強勢品質股的每週紀錄與每天檢查），不改任何規則、不重算回測。
用字照主頁面的規則（wiki/lab/plain-words.md；tests/test_plain.py 掃畫面）。CSS class、JS 函式一律 pk 開頭。
"""
from __future__ import annotations

import html
import json

from ..clock import today_tw
from . import cfgpage as CFP
from . import corepage as CPG
from . import pickcal as PC

MAIN_TIER = "good"                     # 判定好的個股策略＝主要；ref＝其他（收起、行事曆預設不顯示）
OTHER_TIER = "ref"

# 每條策略：選什麼、時程、怎麼分錢（文字照 advice 的規則；數字寫死的只有規則本身的參數）
META = {
    "boom": {"what": "強勢股：每年用之前幾年的資料，找出「之後 60 個交易日容易大漲」的條件，每週挑出符合的股票",
             "when": "每週最後一個交易日收盤出名單，下一個交易日開盤買：新上名單的先買，同一週上名單的依強度；"
                     "買進後第 60 個交易日收盤到期，隔天開盤賣",
             "money": "分 8 格：有空格時把手上的現金平分給空格（一格不到總資金 1/16 就不買），最多 8 檔", "freq": "每週",
             "cond": "開盤直接買，不等買點", "exit": "抱 60 個交易日"},
    "s3": {"what": "可能被納入臺灣50 的股票：審核資料截止日前 25 個交易日，依當天的市值排名，挑漲勢最強的 4 檔",
           "when": "選股日收盤選、隔天開盤買；資料截止日隔天開盤照截止日的名單調整（名單沒有的賣、補到 4 檔）；"
                   "公告沒被納入的隔天開盤賣，其餘在生效前一天收盤賣",
           "money": "4 檔等額", "freq": "每季審核", "cond": "開盤直接買", "exit": "沒被納入隔天賣，納入的生效前一天收盤賣"},
    "v3l": {"what": "季報 EPS 比去年同季成長得最出乎意料的 5 檔大型股（月底市值 300 億以上、20 日均成交值 5,000 萬以上）",
            "when": "季報公布期限（5/15、8/14、11/14、3/31，遇假日順延）收盤選，隔天開盤買（開盤漲停買不到就不買）；抱 60 個交易日後收盤賣",
            "money": "5 檔等額", "freq": "每季", "cond": "開盤漲停買不到就不買", "exit": "抱 60 個交易日"},
    "s5": {"what": "投信連續買超、月營收成長、股價走強、市值 50～1,500 億的成長股（四項條件都要符合）",
           "when": "每月最後一個交易日收盤篩選，隔天開盤買（開盤比前一天收盤高 3% 以上不買）；收盤跌破買進價 20% 停損，"
                   "之後從買進後最高收盤回落 30% 賣（最長抱 250 個交易日）",
           "money": "每檔等額，同時常見最多 16 檔", "freq": "每月", "cond": "開盤比前一天收盤高 3% 以上不買",
           "exit": "跌破買進價 20% 停損，從最高回落 30% 賣"},
    "s1": {"what": "3 家以上投信的主動 ETF 同時加碼的股票",
           "when": "每天收盤出名單，隔天開盤價低於前一天收盤才買；抱 3 個交易日收盤賣（收盤跌破停損價提前賣）",
           "money": "每天最多 5 檔、每檔等額", "freq": "每天", "cond": "開盤低於前一天收盤才買", "exit": "抱 3 個交易日，跌破停損價提前賣"},
    "v7l": {"what": "上個月營收成長得最出乎意料的 5 檔大型股（月底市值 300 億以上、20 日均成交值 5,000 萬以上）",
            "when": "每月 10 日（遇假日順延）收盤換股：不在新名單的賣、隔天開盤買新的，仍在新名單的續抱",
            "money": "5 檔等額", "freq": "每月", "cond": "開盤直接買", "exit": "下個月 10 日不在名單上就賣"},
    "v3m": {"what": "季報 EPS 比去年同季成長得最出乎意料的 5 檔中型股（月底市值 50～300 億、20 日均成交值 5,000 萬以上）",
            "when": "季報公布期限（5/15、8/14、11/14、3/31，遇假日順延）收盤選，隔天開盤買；抱 60 個交易日後收盤賣",
            "money": "5 檔等額", "freq": "每季", "cond": "開盤直接買", "exit": "抱 60 個交易日"},
    "v7m": {"what": "上個月營收成長得最出乎意料的 5 檔中型股（月底市值 50～300 億、20 日均成交值 5,000 萬以上）",
            "when": "每月 10 日（遇假日順延）收盤換股：不在新名單的賣、隔天開盤買新的，仍在新名單的續抱",
            "money": "5 檔等額", "freq": "每月", "cond": "開盤直接買", "exit": "下個月 10 日不在名單上就賣"},
    "qm": {"what": "強勢、賺錢的中大型美股：漲勢勝過 80% 的美股、離 52 週高點 25% 以內、單季營益率 10% 以上、近四季 ROE 15% 以上、市值 20 億美元以上",
           "when": "每週五收盤出名單，下週一開盤照名單順序補空位；收盤跌破 50 日線，下一個交易日開盤賣",
           "money": "最多 8 檔、每檔 12.5%，空的位子放現金", "freq": "每週",
           "cond": "有空位才買，照名單順序", "exit": "收盤跌破 50 日線，下一個交易日開盤賣"},
}
NAMES = {"boom": "新飆股", "qm": "美股強勢品質股"}


def _e(x) -> str:
    return html.escape(str(x if x is not None else ""))


_md, _mdw, _tp = CFP._md, CFP._mdw, CFP._tp


def _pc(x, d: int = 1) -> str:
    return CPG._pc(x, d)


def _pp(x, d: int = 1) -> str:
    """百分比數字（已經是 %）→ ±x.x%。"""
    return "—" if x is None else CPG._pc(x / 100.0, d)


def _w(x) -> str:
    """占這條策略的錢：很小但不是 0 寫「不到 1%」。"""
    if x is None:
        return ""
    return "不到 1%" if 0 < x < 0.005 else f"{x * 100:.0f}%"


# ── 台股 ───────────────────────────────────────────────────────────────────

def tw_keys(A: dict, P: dict | None) -> tuple[list[str], list[str]]:
    """→ (主要, 其他)：新飆股（有那本帳）＋判定好的個股策略照推薦順序；判定普通的另列。高股息換股只當避開清單，不列。"""
    book = [b for b in A.get("book") or [] if b.get("k") != "hd"]
    book.sort(key=lambda b: (b.get("rank") is None, b.get("rank") or 0))
    main = (["boom"] if P else []) + [b["k"] for b in book if b.get("tier") == MAIN_TIER]
    other = [b["k"] for b in book if b.get("tier") == OTHER_TIER]
    return main, other


def _next_buys(evs: list[dict], k: str, n: int = 3) -> str:
    """下幾次進場：「10/30 名單・11/2（一）開盤買」。"""
    out = []
    for e in evs:
        if e["k"] != k or e["act"] not in ("買進",):
            continue
        fix = next((x["d"] for x in evs if x["k"] == k and x["act"] in ("名單", "換股") and x["d"] < e["d"]
                    and not any(y["k"] == k and y["act"] == "買進" and x["d"] < y["d"] < e["d"] for y in evs)), None)
        t = (f"{_md(fix)} 收盤名單・" if fix else "") + f"{_mdw(e['d'])}{e['at']}買" + (f" {len(e['items'])} 檔" if e["items"] else "")
        out.append(t)
        if len(out) >= n:
            break
    return "｜".join(_e(x) for x in out)


LAG_PT = 5.0                           # 成績單的標籤：平均漲跌比同期大盤少（多）這麼多個百分點＝落後（領先）。只是畫面上的標籤，不是任何策略的規則


class Bench:
    """同期大盤：{日期: 收盤}（台股＝加權報酬指數含息、美股＝S&P 500）。讀不到＝空的，算出來都是 None。"""

    def __init__(self, q: dict | None):
        self.q = {d: float(v) for d, v in (q or {}).items() if v}
        self.d = sorted(self.q)

    def _at(self, d: str, before: bool) -> float | None:
        from bisect import bisect_left, bisect_right
        i = (bisect_left(self.d, d) if before else bisect_right(self.d, d)) - 1
        return self.q[self.d[i]] if i >= 0 else None

    def ret(self, ent: str | None, last: str | None) -> float | None:
        """ent 開盤買、到 last 收盤：大盤同一段（ent 前一個交易日收盤起算）。"""
        if not ent or not last or last < ent:
            return None
        a, b = self._at(ent, True), self._at(last, False)
        return b / a - 1 if a and b else None

    def cc(self, a: str | None, b: str | None) -> float | None:
        """a 收盤到 b 收盤。"""
        if not a or not b or b <= a:
            return None
        x, y = self._at(a, False), self._at(b, False)
        return y / x - 1 if x and y else None


def bench(mk: str) -> Bench:
    try:
        if mk == "tw":
            from . import ks as KS
            return Bench(KS.tw_bench())
        from . import heatdata
        return Bench(heatdata.load("us_px_spx"))
    except Exception as e:                                # noqa: BLE001 —— 讀不到：同期大盤那一欄寫「—」
        print(f"[選股] {mk} 同期大盤讀不到：{type(e).__name__}: {e}")
        return Bench({})


def _avg(xs) -> float | None:
    xs = [x for x in xs if x is not None]
    return sum(xs) / len(xs) if xs else None


def curve_stat(d: list, s: list, b: list) -> dict | None:
    """每天的淨值 s 與大盤 b → 從第一次買進前一天收盤起的成績：{"a"（起算日）, "d", "s", "b", "mdd"（這次最深跌）}。
    前面還沒買、淨值不動的日子不算（那幾天大盤的漲跌不算在誰頭上）。"""
    n = min(len(d or []), len(s or []), len(b or []))
    if n < 2:
        return None
    i0 = 0
    while i0 + 1 < n and s[i0 + 1] == s[0]:
        i0 += 1
    if i0 + 1 >= n or not s[i0] or not b[i0]:
        return None
    pk, mdd = s[i0], 0.0
    for x in s[i0:n]:
        pk = max(pk, x)
        mdd = max(mdd, 1 - x / pk)
    return {"a": d[i0], "d": d[n - 1], "s": s[n - 1] / s[i0] - 1, "b": b[n - 1] / b[i0] - 1, "mdd": mdd}


def _ud(x) -> str:
    return "up" if x >= 0 else "dn"


def _hold_tr(h: dict) -> str:
    """現在拿著的一檔（台美同一種列）：股票（為什麼）｜買進｜現價｜漲跌｜同期大盤｜什麼時候賣（手機：現價接在買進後面）。
    買進日不晚於那條策略開始照做那一天的＝照規則推算的買進，標「回測」，漲跌下面另外寫上線以來。"""
    why = "；".join(x for x in (h.get("why"), h.get("w")) if x)
    nm = (f'<a {h["att"]}><b>{_e(h["n"])}</b></a><span class="pkcd">{_e(h["c"])}</span>'
          + (f'<div class="sm2 pkwhy">為什麼：{_e(why)}</div>' if why else ""))
    if h.get("new"):
        buy, px, r = f'{_e(_mdw(h.get("ent")))}開盤<div class="sm2">買進價等這週六的紀錄</div>', "—", "—"
    else:
        buy = (_e(_md(h.get("ent"))) + (f' {_e(_tp(h["epx"]))}' if h.get("epx") is not None else "")
               + ('<span class="pkbt">回測</span>' if h.get("bt") else ""))
        px = _e(_tp(h["px"])) if h.get("px") is not None else "—"
        if h.get("px") is not None:
            buy += f'<span class="pkpm">・現價 {px}</span>'          # 手機：現價接在買進後面（那一欄不另外占一行）
        r = "—" if h.get("r") is None else f'<b class="{_ud(h["r"])}">{_pc(h["r"])}</b>'
        if h.get("bt") and h.get("rl") is not None:
            r += f'<div class="sm2">上線以來 {_pc(h["rl"])}</div>'
    bm = "—" if h.get("bm") is None else _pc(h["bm"])
    return (f'<tr{" class=pknew" if h.get("new") else ""}><td class="l pkhn">{nm}</td><td class="pkhb"><span class="pkwl">買進</span>{buy}</td>'
            f'<td class="pkhp"><span class="pkwl">現價</span>{px}</td><td class="pkhr">{r}</td>'
            f'<td class="pkhm"><span class="pkwl">同期大盤</span>{bm}</td>'
            f'<td class="l pkhs"><span class="pkwl">什麼時候賣</span>{_e(h.get("sell") or "—")}</td></tr>')


def hold_table(rows: list[dict]) -> str:
    return ('<div class="tw"><table class="sxt pkht"><thead><tr><th class="l">股票</th><th>買進</th><th>現價</th><th>漲跌</th>'
            '<th>同期大盤</th><th class="l">什麼時候賣</th></tr></thead><tbody>' + "".join(_hold_tr(h) for h in rows) + "</tbody></table></div>")


def todo_table(rows: list[dict]) -> str:
    """待買進（已經知道是哪幾檔）：股票（為什麼）｜什麼時候買｜備註。"""
    tr = "".join(
        f'<tr><td class="l pkhn"><a {t["att"]}><b>{_e(t["n"])}</b></a><span class="pkcd">{_e(t["c"])}</span>'
        + (f'<div class="sm2 pkwhy">為什麼：{_e(t["why"])}</div>' if t.get("why") else "")
        + f'</td><td class="l pkhb"><span class="pkwl">什麼時候買</span>{_e(t.get("when") or "—")}</td>'
        f'<td class="l pkhs">{_e(t.get("note") or "")}</td></tr>' for t in rows)
    return ('<div class="tw"><table class="sxt pkht pktd"><thead><tr><th class="l">股票</th><th class="l">什麼時候買</th><th class="l">備註</th>'
            f'</tr></thead><tbody>{tr}</tbody></table></div>')


def adv_rows(A: dict, k: str, B: Bench | None = None, last: str | None = None) -> tuple[list[dict], list[dict]]:
    """advice 這條策略持有中、待買進的每一檔 → (持有中的列, 待買進的列)。"""
    held, todo = [], []
    for p in A.get("picks") or []:
        if p.get("k") != k:
            continue
        c, why = p["c"], "；".join(p.get("why") or [])
        it = {"c": c, "n": p.get("n") or c, "att": CFP._ck(c), "why": why}
        if p.get("act") == "持有中":
            sell = (f'{_md(p["out"])} 收盤' + ("換股" if (k or "").startswith("v7") else "賣")) if p.get("out") else \
                (f'停損 {_tp(p["stop"])}' if p.get("stop") is not None else "")
            held.append(dict(it, ent=p.get("ent"), epx=p.get("entry"), px=p.get("now"), since=p.get("since"),
                             r=None if p.get("now_r") is None else p["now_r"] / 100.0, bt=bool(p.get("bt")), rl=p.get("rl"),
                             bm=B.ret(p.get("ent"), last) if B else None, sell=sell))
        else:
            note = [f'參考價 {_tp(p["px"])}'] if p.get("px") is not None else []
            if p.get("stop") is not None:
                note.append(f'停損 {_tp(p["stop"])}')
            if p.get("tent"):
                note.append(f'名單 {_md(p.get("fix"))} 收盤定案')
            todo.append(dict(it, when=f'{_mdw(p.get("ent"))}開盤買' if p.get("ent") else "待買進", note="・".join(note)))
    return held, todo


def boom_rows(P: dict, B: Bench | None = None) -> tuple[list[dict], list[dict]]:
    hn = P.get("hold_n") or 60
    held, todo = [], []
    for h in P.get("hold") or []:
        sell = f'{_md(h.get("out"))} 開盤賣' + (f"（已滿 {hn} 個交易日）" if h.get("sell") else f'（{_md(h.get("due"))} 收盤滿 {hn} 個交易日）')
        held.append({"c": h["c"], "n": h.get("n") or h["c"], "att": CFP._ck(h["c"]), "ent": h.get("ent"), "epx": h.get("epx"),
                     "px": h.get("px"), "r": h.get("r"), "bt": bool(h.get("bt")), "rl": h.get("rl"), "since": P.get("take"),
                     "bm": B.ret(h.get("ent"), P.get("d")) if B else None, "sell": sell, "why": "；".join(h.get("why") or []),
                     "w": f'占這條策略的錢 {_w(h["w"])}' if h.get("w") is not None else ""})
    for x in P.get("buy") or []:
        if not x.get("fill"):
            continue
        why = ([f'強度 {x["rs"]:.0f}（漲勢勝過 {x["rs"]:.0f}% 的股票）'] if x.get("rs") is not None else []) + (x.get("why") or [])
        todo.append({"c": x["c"], "n": x.get("n") or x["c"], "att": CFP._ck(x["c"]), "why": "；".join(why),
                     "when": f'{_mdw(P.get("next"))}開盤買', "note": f'{_md(P.get("wk"))} 的名單・約 12.5%'})
    return held, todo


def us_rows(G: dict, B: Bench | None = None) -> tuple[list[dict], list[dict], list[dict]]:
    """美股強勢品質股 → (持有中的列, 待買進的列, 最近賣掉的)。買進價＝每週紀錄記的；現價＝買進價×（1＋最新的漲跌）。"""
    nms, n = G.get("nms") or {}, G.get("n") or {}
    wk = {h["c"]: h for h in n.get("hold") or []}
    held, todo, gone = [], [], []
    for r in G.get("rows") or []:
        c = r["c"]
        it = {"c": c, "n": CFP._uname(c, nms), "att": CFP._ua(c, G)}
        if r.get("sell"):
            sell = f'{_mdw(r["sell"])}開盤賣（{_md(r.get("trig"))} 收盤跌破 50 日線）'
        elif r.get("pct") is not None:
            sell = f'收盤跌破 50 日線才賣（現在比 50 日線{"高" if r["pct"] >= 0 else "低"} {abs(r["pct"]) * 100:.1f}%）'
        else:
            sell = "收盤跌破 50 日線才賣"
        why = (f'這週名單第 {r["rk"]} 名' + (f'、強度 {r["rs"]:.0f}（漲勢勝過 {r["rs"]:.0f}% 的美股）' if r.get("rs") is not None else "")) \
            if r.get("rk") else ""
        w = f'占這條策略的錢 {_w(r["w"])}' if r.get("w") is not None else ""
        if r.get("new"):
            held.append(dict(it, ent=r.get("ent"), new=True, r=None, bm=None, sell=sell, why=why, w=w))
            continue
        epx = (wk.get(c) or {}).get("epx")
        held.append(dict(it, ent=r.get("ent"), epx=epx, px=epx * (1 + r["r"]) if epx and r.get("r") is not None else None,
                         r=r.get("r"), bt=bool(r.get("bt")), rl=r.get("rl"), since=CFP.QX.QM_LIVE,
                         bm=B.ret(r.get("ent"), G.get("d")) if B else None, sell=sell, why=why, w=w))
    for x in G.get("todo") or []:
        if (x.get("w") or 0) <= 1e-3:
            continue
        todo.append({"c": x["c"], "n": CFP._uname(x["c"], nms), "att": CFP._ua(x["c"], G), "when": f'{_mdw(x["d"])}開盤買',
                     "note": f'約 {_w(x["w"])}', "why": f'這週名單第 {x["rk"]} 名' if x.get("rk") else ""})
    for x in G.get("gone") or []:
        gone.append({"c": x["c"], "n": CFP._uname(x["c"], nms), "att": CFP._ua(x["c"], G), "on": x.get("on"), "trig": x.get("trig"),
                     "r": (wk.get(x["c"]) or {}).get("r"), "rd": n.get("d")})
    return held, todo, gone


def gone_line(gone: list[dict]) -> str:
    """最近賣掉的（美股：跌破 50 日線、賣出日已經過了）：賣掉以後的成交價要等下一份每週紀錄，先寫上一份紀錄收盤時的漲跌。"""
    if not gone:
        return ""
    def one(x):
        t = f'{_mdw(x["on"])}開盤賣（{_md(x.get("trig"))} 收盤跌破 50 日線' + (f'；{_md(x.get("rd"))} 收盤時 {_pc(x["r"])}' if x.get("r") is not None else "") + "）"
        return f'<a {x["att"]}>{_e(x["n"])}</a> {_e(t)}'
    return '<div class="pkrl pkgone">最近賣掉的：' + "、".join(one(x) for x in gone) + "。</div>"


def _past_adv(b: dict) -> str:
    e, al, u = b.get("exp") or {}, b.get("all") or {}, b.get("unit") or "次"
    if not e.get("n"):
        return "還沒有已經賣掉的交易。"
    one = "檔" if u == "檔" else "次"
    t = (f'{_e(e.get("d0"))}～{_e(e.get("d1"))} 照做 {e["n"]} {u}：每{u}平均 <b>{_pp(e.get("avg"))}</b>、中位 {_pp(e.get("med"))}，'
         f'{e.get("win")}% 賺錢，最差一{one} {_pp(e.get("lo"))}（同一段大盤每{u} {_pp(e.get("mk"))}）。')
    if al.get("cagr") is not None:
        t += (f'全部資金照做一年 <b>{_pp(al["cagr"])}</b>、最慘時跌 {_pp(-abs(al.get("mdd") or 0), 0).lstrip("−")}'
              f'（大盤一年 {_pp(al.get("tr_cagr"))}、最慘時跌 {_pp(-abs(al.get("tr_mdd") or 0), 0).lstrip("−")}）。')
    return t


def _notes_adv(k: str, b: dict) -> list[str]:
    e = b.get("exp") or {}
    out = []
    n = e.get("n") or 0
    if k == "s3":
        out.append(f"過去只有 {n} 次審核可以照做；資料截止日以前名單還會變。")
    elif k == "s5":
        out.append(f"跌 20% 才停損，盤整的時候常被洗出場（{e.get('win', '—')}% 賺錢，靠少數大漲的股票）。")
    elif k == "s1":
        out.append("只抱 3 天，手續費和價差吃掉不少。")
    elif n and n < 30:
        out.append(f"過去只照做 {n} {b.get('unit') or '次'}。")
    if e.get("lo") is not None:
        out.append(f"最差一{'檔' if (b.get('unit') or '次') == '檔' else '次'} {_pp(e['lo'])}。")
    return out


def halt_note(k: str, live: dict | None = None) -> str:
    """策略熔斷（ks，ksspec VER 2）暫停中的策略：卡片最上面一句。沒有暫停（或讀不到）＝空字串。"""
    from . import ks as KS
    sl = ((live if live is not None else KS.load_live()) or {}).get("slices") or {}
    sk = next((x for x, y in KS.PICK.items() if y == k), None)
    v = sl.get(sk) if sk else None
    if not v or v.get("st") != "pause":
        return ""
    t = v.get("trig") or {}
    pc = lambda x: CPG._pc(x, 1, False)                   # noqa: E731
    return (f'<div class="pkhalt"><b>暫停中</b>：{_e(CPG._md(t.get("d")))} 收盤落後大盤 {pc(t.get("lag"))}，超過熔斷邊界 '
            f'{pc(v["dd"])}。下一個交易日收盤把這一份換現金，下面的買進先不做；紙上照記，再比大盤多賺 '
            f'{pc(v.get("need"))} 回到那天的水準就自動買回。</div>')


def score_of(held: list[dict], live: dict | None = None) -> dict:
    """一條策略現在拿著的股票 → 成績單的一列：檔數、平均漲跌、同期大盤（每一檔各自那一段的平均）、差幾個百分點。"""
    ok = [h for h in held if h.get("r") is not None]
    both = [h for h in ok if h.get("bm") is not None]
    avg = _avg(h["r"] for h in ok)
    bm = _avg(h["bm"] for h in both) if ok and len(both) == len(ok) else None
    return {"n": len(held), "new": len(held) - len(ok), "avg": avg, "bm": bm,
            "diff": (avg - bm) * 100 if avg is not None and bm is not None else None, "live": live}


def held_live(held: list[dict], B: Bench, last: str | None) -> dict | None:
    """沒有每天記帳的策略：現在這幾檔從開始照做那天收盤算（比較晚買的從買進算）→ {"a", "s", "b"}。"""
    ok = [h for h in held if h.get("r") is not None]
    if not ok:
        return None
    s, b, a = [], [], []
    for h in ok:
        if h.get("bt") and h.get("rl") is not None:
            s.append(h["rl"]), b.append(B.cc(h.get("since"), last)), a.append(h.get("since"))
        else:
            s.append(h["r"]), b.append(h.get("bm")), a.append(h.get("ent"))
    a = [x for x in a if x]
    return {"a": min(a) if a else None, "s": _avg(s), "b": _avg(b) if all(x is not None for x in b) else None,
            "same": not any(h.get("bt") for h in ok)}          # 全部都是開始照做以後才買的：和平均漲跌是同一個數字


def past_cmp_adv(b: dict, held: list[dict]) -> tuple[str, bool]:
    """這一次和過去最差的一次比 → (一句, 是不是比過去最差還差)。"""
    e = b.get("exp") or {}
    ok = [h["r"] for h in held if h.get("r") is not None]
    if not ok or e.get("lo") is None or not e.get("n"):
        return "", False
    if (b.get("unit") or "次") == "檔":
        w = min(ok)
        return f'這次最差一檔 {_pc(w)}；過去最差一檔 {_pp(e["lo"])}（{e["n"]} 檔）', w * 100 < e["lo"]
    a = _avg(ok)
    return f'這一次平均 {_pc(a)}；過去最差一次 {_pp(e["lo"])}（{e["n"]} 次）', a * 100 < e["lo"]


def past_cmp_curve(live: dict | None, bt_mdd, y0) -> tuple[str, bool]:
    if not live or not bt_mdd:
        return "", False
    return (f'這次最深跌 {live["mdd"] * 100:.1f}%；過去最深跌 {bt_mdd * 100:.0f}%' + (f'（{y0} 年起）' if y0 else ""), live["mdd"] > bt_mdd)


def _pt(x: float) -> str:
    return ("+" if x >= 0 else "−") + f"{abs(x):.1f}"


def score_tags(r: dict) -> str:
    tg = []
    if r.get("halt"):
        tg.append(("h", "暫停中"))
    if not r["n"]:
        tg.append(("w", "空手"))
    elif r.get("diff") is not None and r["diff"] <= -LAG_PT:
        tg.append(("s", "落後大盤"))
    elif r.get("diff") is not None and r["diff"] >= LAG_PT:
        tg.append(("b", "領先大盤"))
    if r.get("worse"):
        tg.append(("s", "比過去最差還差"))
    return "".join(f'<span class="pkst {c}">{t}</span>' for c, t in tg)


def score_box(mk: str, rows: list[dict], d: str | None, bname: str) -> str:
    """成績單（每個市場最上面）：每條主要策略一列——現在拿著幾檔、平均漲跌、同期大盤、差、開始照做以來、跟過去比。
    只整理策略卡上同一批數字，不改任何規則（docs/lab_stock_page_plan.md 第 4.1 節）。"""
    if not rows:
        return ""
    tr = []
    for r in rows:
        c = f' style="--c:var(--cfc{r["col"]})"' if r.get("col") else ""
        n = "—" if not r["n"] else f'{r["n"]} 檔' + (f'<div class="sm2">{r["new"]} 檔剛買，還沒有漲跌</div>' if r.get("new") else "")
        avg = "—" if r.get("avg") is None else f'<b class="{_ud(r["avg"])}">{_pc(r["avg"])}</b>'
        bm = "—" if r.get("bm") is None else _pc(r["bm"])
        df = "—" if r.get("diff") is None else f'<b class="{_ud(r["diff"])}">{_pt(r["diff"])}</b>'
        L = r.get("live") or {}
        if L.get("s") is None:
            lv = "—"
        elif L.get("same"):
            lv = f'{_e(_md(L.get("a")))} 買的，和平均漲跌一樣'
        else:
            lv = ((f'{_e(_md(L["a"]))} 起 ' if L.get("a") else "") + f'<b class="{_ud(L["s"])}">{_pc(L["s"])}</b>'
                  + (f'（大盤 {_pc(L["b"])}）' if L.get("b") is not None else ""))
        past = _e(r.get("past") or "") or (f'下次 {r["next"]}' if r.get("next") else "—")
        tr.append(f'<tr{c}><td class="l pkscn"><a class="tg" data-to="pk-{_e(r["k"])}">{_e(r["name"])}</a>{score_tags(r)}</td>'
                  f'<td class="pkscq"><span class="pkwl">現在拿著</span>{n}</td><td class="pksca"><span class="pkwl">平均漲跌</span>{avg}</td>'
                  f'<td class="pkscb"><span class="pkwl">同期大盤</span>{bm}</td><td class="pkscd"><span class="pkwl">差</span>{df}</td>'
                  f'<td class="l pkscl"><span class="pkwl">開始照做以來</span>{lv}</td>'
                  f'<td class="l pkscp"><span class="pkwl">跟過去比</span>{past}</td></tr>')
    return (f'<section class="sec" id="pk-{mk}-score" data-nav="成績單"><h2 class="cfh">成績單<span class="sub">'
            f'{_e(_md(d))} 收盤・主要 {len(rows)} 條策略現在拿著的股票，和同一段時間的大盤比</span></h2>'
            '<div class="tw"><table class="sxt pksc"><thead><tr><th class="l">策略</th><th>現在拿著</th><th>平均漲跌</th><th>同期大盤</th>'
            '<th>差</th><th class="l">開始照做以來</th><th class="l">跟過去比</th></tr></thead><tbody>' + "".join(tr) + '</tbody></table></div>'
            f'<div class="pkwn">平均漲跌＝現在拿著的每一檔從買進到最新收盤，平均起來；同期大盤＝每一檔同一段時間的{" " if bname[:1].isascii() else ""}{_e(bname)}，平均起來；'
            '差＝兩個相減，單位是百分點。開始照做以來：新飆股、美股強勢品質股是照規則記的整本帳（含已經賣掉的），從第一次買進前一天收盤算；'
            '其他是現在這幾檔，從開始照做那天收盤算。</div></section>')


def next_lines(evs: list[dict], k: str, att, n: int = 4) -> list[tuple[str, str]]:
    """這條策略接下來幾件事（和行事曆同一份事件）：哪一天開盤／收盤｜買、賣哪幾檔，或照規則會出新名單。att＝代號 → 連結屬性。"""
    out = []
    for e in evs:
        if e["k"] != k or e["act"] == "財報":
            continue
        a, its = e["act"], e["items"]
        cls = "up" if a == "買進" else "dn" if a == "賣出" else ""
        if its:
            nm = "、".join(f'<a {att(i["c"])}>{_e(i["n"])}</a>' for i in its[:8]) + (f" 等 {len(its)} 檔" if len(its) > 8 else "")
            t = f'<b class="{cls}">{_e(_ACT.get(a, a))} {len(its)} 檔</b>：{nm}' + (f'（{_e(e["note"])}）' if e.get("note") else "")
        else:
            t = f'<b>{_e("出新名單" if a == "名單" else a)}</b>' + (f'：{_e(e["note"])}' if e.get("note") else "")
        out.append((f'{_mdw(e["d"])}{e["at"]}', t))
        if len(out) >= n:
            break
    return out


def next_box(lines: list[tuple[str, str]], sub: str = "") -> str:
    if not lines:
        return ""
    return ('<div class="pktodo"><h3>接下來' + (f'<span class="sub">{_e(sub)}</span>' if sub else "") + '</h3>'
            + "".join(f'<div class="pktl"><span>{_e(a)}</span><span>{b}</span></div>' for a, b in lines) + "</div>")


def _card(k: str, name: str, col: int | None, held: list[dict], todo: list[dict], evs: list[dict], past: str, notes: list[str], *,
          nxt: str = "", after: str = "", extra: str = "", link: str = "", empty: str | None = "", sc: dict | None = None,
          gone: str = "") -> str:
    """策略卡（台美、每條策略同一個模板）：標題（名稱・多久一次・現在拿著幾檔・平均漲跌對同期大盤）→ 暫停的話一句 →
    現在拿著（hold_table）→ 接下來（nxt）→ 待買進（todo_table）→ after（名單）→ 規則、過去照做、風險（收起）→ extra、連結。
    empty＝None 不寫「沒有部位」。"""
    m = META.get(k) or {}
    sty = f' style="--pkc:var(--cfc{col})"' if col else ""
    nx = _next_buys(evs, k)
    dl = (f'<dl class="pkdl"><dt>選什麼</dt><dd>{_e(m.get("what"))}</dd>'
          f'<dt>什麼時候</dt><dd>{_e(m.get("when"))}' + (f'<span class="pknx">下幾次進場：{nx}</span>' if nx else "") + '</dd>'
          f'<dt>怎麼分錢</dt><dd>{_e(m.get("money"))}</dd><dt>過去照做</dt><dd>{past}</dd>'
          + (f'<dt>風險</dt><dd>{"<br>".join(_e(x) for x in notes)}</dd>' if notes else "") + '</dl>')
    halt = halt_note(k)
    st = ('<span class="pkst h">暫停中</span>' if halt else "") + (f'<span class="pkst">拿著 {len(held)} 檔</span>' if held else '<span class="pkst w">空手</span>')
    if sc and sc.get("avg") is not None:
        st += f'<span class="sub">平均 {_pc(sc["avg"])}' + (f'（同期大盤 {_pc(sc["bm"])}）' if sc.get("bm") is not None else "") + '</span>'
    body = ""
    if held:
        body += (f'<h3 class="cfh3">現在拿著 {len(held)} 檔<span class="sub">點股票看走勢、籌碼、財報</span></h3>' + hold_table(held))
    elif not todo and empty is not None:
        body += f'<div class="pkempty">{_e(empty or "現在沒有部位，也沒有已經出來的名單。")}</div>'
    body += gone + nxt
    if todo:
        body += f'<h3 class="cfh3">待買進 {len(todo)} 檔</h3>' + todo_table(todo)
    body += after
    return (f'<section class="sec pkcard{" pkc" if col else " pkcx"}" id="pk-{_e(k)}" data-nav="{_e(PC.SHORT.get(k, name))}"{sty}>'
            f'<h2 class="pkh"><i class="pkdot"></i>{_e(name)}<span class="sub">{_e(m.get("freq") or "")}</span>{st}</h2>'
            f'{halt}{body}<details class="cfdet pkdet pkrule"><summary>規則、過去照做、風險</summary>{dl}</details>{extra}'
            + (f'<div class="pklk">{link}</div>' if link else "") + '</section>')


W9_FILE = "tw-superstock-lab/reports/W9_results.json"     # 書上的選股＋書上的買點（W9 主規格；新飆股不等買點的理由）
W10_FILE = "tw-superstock-lab/reports/W10_results.json"   # 新飆股買法（8 格、新上名單先）的回測（sxfixspec；docs/lab_boom_v2_plan.md 第 9 節）


def w10() -> dict:
    """W10 回測摘要：{"pick": 換成的做法, "cur": 原本的做法, "tr": 加權報酬指數}，每個 {cagr: {all,h1,h2}, mdd, yearly, cap}。讀不到＝{}。"""
    from pathlib import Path
    try:
        d = json.loads((Path(__file__).resolve().parents[2] / W10_FILE).read_text(encoding="utf-8"))
    except Exception:                                    # noqa: BLE001
        return {}
    R = d.get("runs") or {}
    if d.get("verdict") != "換" or d.get("pick") not in R:
        return {}
    out = {"pick": R[d["pick"]], "cur": R.get(d.get("current")) or {}, "tr": d.get("bench_tr") or {}, "last": d.get("last"),
           "skip": R.get(d["pick"].replace("-off-", "-on-")) or {}}      # 同一組、只差「漲太遠先不買」
    try:
        w9 = json.loads((Path(__file__).resolve().parents[2] / W9_FILE).read_text(encoding="utf-8"))
        out["book"] = (w9.get("runs") or {}).get(w9.get("main")) or {}
    except Exception:                                    # noqa: BLE001
        out["book"] = {}
    return out


def nowait_txt(W: dict) -> str:
    """新飆股為什麼不等買點（docs/lab_pick_arch_plan.md 第 2 節）：同一份名單試過的兩種等法都比較差。讀不到數字＝只寫做法。"""
    a, sk, bk = (W.get("pick") or {}).get("cagr") or {}, (W.get("skip") or {}).get("cagr") or {}, (W.get("book") or {}).get("cagr") or {}
    y22 = ((W.get("pick") or {}).get("yearly") or {}).get("2022")
    s = "這條不等買點：名單出來，下一個交易日開盤就買。"
    if a.get("all") is not None and sk.get("all") is not None and bk.get("all") is not None:
        s += (f'2019 年起試過的兩種等法都比較差：同一份名單漲太遠先不買，一年 {_pc(sk["all"])}；照書上的選股和買點，一年 {_pc(bk["all"])}；'
              f'現在的做法一年 {_pc(a["all"])}' + (f'（2022 年 {_pc(y22)}）' if y22 is not None else "") + "。")
    return s + "之後會試「到條件才買」（開低、拉回、創新高），比較好才換。"


def _tw_days(a: str, b: str) -> tuple[str, str, list[str]]:
    """台股交易日（頁面算「照規則哪天賣」用）：範圍＋範圍內休市的平日（週末不列）。"""
    from datetime import date, timedelta
    x, end, hol = date.fromisoformat(a), date.fromisoformat(b), []
    while x <= end:
        if x.weekday() < 5 and PC._closed("tw", x):
            hol.append(x.isoformat())
        x += timedelta(days=1)
    return a, b, hol


def boom_box(P: dict) -> dict | None:
    """新飆股卡片在瀏覽器畫的部分（8 格、照規則排隊的名單、自己標的觀察／已買）：
    rows＝[代號, 名稱, 強度, 上名單週數, 符合哪一條, 收盤, 現況]（照規則買的順序），現況 h＝拿著、b＝照規則會買、w＝等空位；
    hold＝8 格裡拿著的 [代號, 名稱, 哪天開盤賣, 是不是這次賣]（不在名單上的也列，8 格才畫得出來）。
    只放這條策略自己用的東西（docs/lab_pick_arch_plan.md）：書上的買點、離 52 週高點不放——新飆股不等買點，
    放在一起就變成「說要買、又說還沒到」。2026-10-30 位置圖（上名單週數×強度）看不懂，改成 8 格＋排隊（第 9 節）。"""
    K = (P or {}).get("pick") or {}
    if not K.get("rows"):
        return None
    held = {h["c"] for h in P.get("hold") or []}
    sell = {h["c"] for h in P.get("hold") or [] if h.get("sell")}
    slots = P.get("slots") or 8
    rec = not K.get("trial") and P.get("wk") == K.get("d") and P.get("buy")   # 正式名單、那本帳已經照它排好要買的
    fill = {x["c"] for x in P.get("buy") or [] if x.get("fill")}
    free = slots - (len(held) - len(sell))
    last = K.get("last") or P.get("d")
    nx = PC.next_day("tw", K["d"]) if K.get("d") else None
    old = not K.get("trial") and not rec and bool(nx and last and nx <= last)   # 那份名單的買進日已經過了（這一週的還沒算出來）：不能再叫人買
    rows, k = [], 0
    for r in K["rows"]:
        c = r["c"]
        if c in held:
            stt = "h"
        elif rec:
            stt = "b" if c in fill else "w"
        elif old:
            stt = "w"
        else:
            stt = "b" if k < free else "w"
            k += 1
        rows.append([c, r.get("n") or c, r.get("rs"), r.get("wk") or 1, "；".join(r.get("why") or []), r.get("px"), stt])
    from datetime import date, timedelta
    d0 = (date.fromisoformat(last) - timedelta(days=240)).isoformat()
    d1 = (date.fromisoformat(last) + timedelta(days=200)).isoformat()
    a, b, hol = _tw_days(d0, d1)
    return {"d": K.get("d"), "last": last, "trial": bool(K.get("trial")), "fix": P.get("next_wk") if K.get("trial") else None,
            "buyd": PC.next_day("tw", P["next_wk"]) if K.get("trial") and P.get("next_wk") else nx, "top": slots, "free": free,
            "past": old, "wait": "、".join(P.get("wait") or []) if old else "",
            "rows": rows, "hold": [[h["c"], h.get("n") or h["c"], h.get("out"), bool(h.get("sell"))] for h in P.get("hold") or []],
            "hr": {h["c"]: round(h["r"], 4) for h in P.get("hold") or [] if h.get("r") is not None},
            "px": K.get("px") or {}, "td": [a, b, hol], "hn": P.get("hold_n") or 60}


def _todo_box(P: dict, X: dict | None) -> str:
    """這週要做的事（照新飆股的規則，從現金開始）：要賣的、要買的、下一份名單。"""
    lines = []
    sells = [h for h in P.get("hold") or [] if h.get("sell")]
    if sells and P.get("next"):
        lines.append((f'{_mdw(P["next"])}開盤', f'<b class="dn">賣 {len(sells)} 檔</b>：' + "、".join(_e(h.get("n") or h["c"]) for h in sells)
                      + f'（滿 {P.get("hold_n") or 60} 個交易日）'))
    if X:
        b = [r for r in X["rows"] if r[6] == "b"]
        if X["trial"]:
            if X.get("fix"):
                lines.append((f'{_mdw(X["fix"])}收盤', "名單定案（這一週到現在還在變）"))
            if b and X.get("buyd"):
                lines.append((f'{_mdw(X["buyd"])}開盤', f'<b class="up">買 {len(b)} 檔</b>（照 {_md(X["last"])} 收盤試算）：'
                              + "、".join(_e(r[1]) for r in b)))
        elif X.get("past"):
            fri = P.get("wk_today") and X.get("wait")
            lines.append((f'{_mdw(X["last"])}收盤' if fri else "", (f'名單等{" " if X["wait"][0].isdigit() else ""}{_e(X["wait"])}到齊才定案' if X.get("wait") else "這一週的名單還沒算出來")
                          + (f'，最晚 {_mdw(P["next"])}早上' if fri and P.get("next") else "") + f'；下面先列 {_md(X["d"])} 那份，買進的日子已經過了'))
        elif b and X.get("buyd"):
            lines.append((f'{_mdw(X["buyd"])}開盤', f'<b class="up">買 {len(b)} 檔</b>（{_md(X["d"])} 的名單）：' + "、".join(_e(r[1]) for r in b)))
        elif X.get("free", 0) <= 0:
            lines.append(("", "8 格都滿了：等有股票到期賣掉才買新的"))
    if not X or not X["trial"]:
        nw = P.get("next_wk")
        if nw:
            lines.append((f'{_mdw(nw)}收盤', "下一份名單"))
    if not lines:
        return ""
    return ('<div class="pktodo"><h3>接下來<span class="sub">' + ("照規則" if P.get("hold") else "照規則、從現金開始") + '</span></h3>'
            + "".join(f'<div class="pktl"><span>{_e(a)}</span><span>{b}</span></div>' for a, b in lines) + "</div>")


def boom_card(P: dict, evs: list[dict], bundle: dict, X: dict | None, col: int, held: list[dict] | None = None,
              todo: list[dict] | None = None, sc: dict | None = None, W: dict | None = None) -> str:
    """新飆股（docs/lab_boom_v2_plan.md 第 8、9 節；docs/lab_pick_arch_plan.md 第一段、第 9 節；模板＝_card）：
    現在拿著（和別的策略同一張表）→ 接下來 → 我的（觀察／已買，存在這台裝置）→ 這週名單（8 格、為什麼是這幾檔、照規則排隊：
    上名單週數分段、排第幾、買完的位置一條虛線、標自己的狀態）→ 為什麼不等買點 → 規則（收起）→ 原本那一本（收起）。
    書上的買點不放在這張卡（原本的飆股名單在研究紀錄）。名單在瀏覽器畫（pkBoomDraw）；X＝boom_box（tw_view 算一次）。"""
    W = w10() if W is None else W
    if W.get("pick"):
        a, c, t = W["pick"], W.get("cur") or {}, W.get("tr") or {}
        past = (f'2019 年起照做一年 <b>{_pc(a["cagr"]["all"])}</b>、最慘時跌 {a["mdd"]["all"] * 100:.0f}%'
                f'（同一段大盤一年 {_pc((t.get("cagr") or {}).get("all"))}、最慘時跌 {(t.get("mdd") or {}).get("all", 0) * 100:.0f}%；'
                f'原本每檔 12.5%、最多 20 檔的買法一年 {_pc((c.get("cagr") or {}).get("all"))}、最慘時跌 {(c.get("mdd") or {}).get("all", 0) * 100:.0f}%）。'
                "每一年只用之前幾年的資料找條件。")
        yr = str(W.get("last") or "2026")[:4]                 # 回測最後一年（資料到 last；過了年還沒重算就寫年份，不能叫今年）
        y, yc = (a.get("yearly") or {}).get(yr), (c.get("yearly") or {}).get(yr)
        yw = "今年" if yr == str(today_tw().year) else f"{yr} 年"
        notes = ["8 格、新上名單先買，是用 2019–2022 年的成績挑的；2023 年起只比原本的買法多 "
                 f'{((a["cagr"]["h2"] - (c.get("cagr") or {}).get("h2", 0)) * 100):.1f} 個百分點'
                 + (f'，{yw}到 {_md(W.get("last"))} {_pc(y)}（原本的買法 {_pc(yc)}）' if y is not None and yc is not None else "") + "。",
                 "最多 8 檔：每年漲最多的股票買到的次數比原本少一半，但每一檔都放到一格的錢。",
                 "為什麼抱 60 天：條件是用「買進後 60 個交易日」的漲幅找出來的；到期還在名單上就續抱，試過多半比較差。",
                 "回測從 2019 年起，大多是上漲的年份；最慘時跌得比大盤深很多。"]
    else:
        past, notes = "還沒有回測的數字。", []
    L = (sc or {}).get("live") or {}
    if L.get("s") is not None:
        notes.append(f'{_md(sx_start())} 起照 8 格的規則記錄：到 {_md(L.get("d"))} {_pc(L["s"])}'
                     + (f'（同期大盤 {_pc(L["b"])}）' if L.get("b") is not None else "") + f'，這次最深跌 {L["mdd"] * 100:.1f}%。')
    else:
        notes.append(f'{_md(sx_start())} 起照 8 格的規則記錄，還沒有上線後的成績。')
    if held is None or todo is None:
        held, todo = boom_rows(P)
    after = '<div class="pkmine" id="pkmine"></div>'
    if X:
        after += ('<h3 class="cfh3" id="pkbxh">這週名單<span class="sub">'
                  + (f'{_e(_md(X["last"]))} 收盤試算・{_e(_md(X["fix"]))} 收盤定案' if X["trial"] else f'{_e(_md(X["d"]))} 收盤')
                  + '</span></h3><div class="pkbx" id="pkbx"></div>'
                  + f'<p class="pknw">{_e(nowait_txt(W))}</p>'
                  '<div class="pkrl">原本的飆股名單（書上的買點）移到<a data-go="plan" data-pm="tw" data-at="cf-tw-sx">研究紀錄</a>。</div>')
    else:
        nw = P.get("next_wk")
        after += f'<div class="pkempty">{_e(f"下一份名單 {_mdw(nw)}收盤出來。" if nw else "還沒有名單。")}</div>'
    extra = ""
    R6 = ((bundle or {}).get("stk") or {}).get("boom") or {}
    if R6.get("hold"):
        extra = ('<details class="cfdet pkdet pkrec"><summary>原本每檔 12.5% 的那一本</summary>'
                 f'<div class="pkrl">原本每檔 12.5%、最多 20 檔的那一本（{_md(R6.get("take"))} 從回測接手）拿著 {len(R6["hold"])} 檔：'
                 + "、".join(f'<a {CFP._ck(h["c"])}>{_e(h.get("n") or h["c"])}</a>' for h in R6["hold"])
                 + '。<a data-go="plan" data-pm="tw" data-at="cf-tw-h">每一檔（研究紀錄）</a></div></details>')
    return _card("boom", NAMES["boom"], col, held, [], evs, past, notes, nxt=_todo_box(P, X), after=after, extra=extra, sc=sc,
                 link='<a data-go="plan" data-pm="tw" data-at="cf-tw-y">今年每一筆（研究紀錄）</a>',
                 empty=None if X else f'8 格那一本從現金開始，{_mdw(P.get("next_wk") or "")}收盤的名單起照規則買。')


def lead_box(L: dict | None) -> str:
    """大盤修正中的強勢股（《超級績效》；leadspec VER 2；docs/lab_crash_leaders_plan.md）：只列名單、每週記下來，不是會買賣的策略，
    沒有成績單、不進行事曆。大盤不在修正中（離 52 週高點不到 15%）＝整塊不放。L＝analyze 的 lead（leaders.screen，列另帶 wk 連續幾週）。"""
    if not L or not (L.get("mkt") or {}).get("corr"):
        return ""
    mk, rows = L["mkt"], L.get("rows") or []
    v2 = mk.get("vs200")
    line = (f'加權指數 {_e(_md(L["d"]))} 收盤 {mk["close"]:,.0f}，比過去一年最高的 {mk["hi"]:,.0f} 低 <b>{-mk["dd"] * 100:.1f}%</b>'
            + ("" if v2 is None else f'，在 200 日線{"下" if v2 < 0 else "上"} {abs(v2) * 100:.1f}%') + "。")
    book = ("書上的說法：大盤還在跌，先把名單列出來看、不買新的；等大盤站回 200 日線、名單上的股票一檔一檔突破，先突破的常是下一段領頭的。"
            if mk.get("below200") else "大盤已經站回 200 日線。書上的說法：名單上先突破的股票，常是下一段領頭的。")
    tr = ""
    for r in rows:
        g = []
        if r.get("ey") is not None:
            g.append(f'EPS {_pc(r["ey"], 0)}')
        if r.get("ry3") is not None:
            g.append(f'近 3 月營收 {_pc(r["ry3"], 0)}')
        pos = r.get("st") or ""
        if r.get("piv"):
            pos += f'・樞紐 {_tp(r["piv"])}' + (f'・停損 {_tp(r["stop"])}' if r.get("stop") else "")
        wk = r.get("wk") or 0
        tr += (f'<tr><td class="l pkhn"><a {CFP._ck(r["c"])}><b>{_e(r["n"])}</b></a><span class="pkcd">{_e(r["c"])}</span>'
               + (f'<div class="sm2">連續 {wk} 週在名單上</div>' if wk >= 2 else "")
               + f'</td><td class="pkhr"><span class="pkwl">離自己的高點</span><b>{_pc(r["d52h"])}</b></td>'
               f'<td class="pkhb"><span class="pkwl">強度</span>{r["rs"]:.0f}</td>'
               f'<td class="pkhm"><span class="pkwl">收盤</span>{_e(_tp(r["px"]))}</td>'
               f'<td class="l pkhs">比去年：{_e("・".join(g) or "—")}'
               + ('<div class="sm2">書上的選股三關都過（EPS、營收都多 25% 以上，其中一個在加速）</div>' if r.get("gates") else "")
               + f'<div class="sm2">位置：{_e(pos or "—")}</div></td></tr>')
    body = (('<div class="tw"><table class="sxt pkht"><thead><tr><th class="l">股票</th><th>離自己的高點</th><th>強度</th><th>收盤</th>'
             f'<th class="l">比去年・位置</th></tr></thead><tbody>{tr}</tbody></table></div>') if rows else
            f'<div class="pkempty">{_e(_md(L["d"]))} 收盤沒有一檔四個條件都符合。</div>')
    dl = ('<dl class="pkdl"><dt>什麼時候列</dt><dd>加權指數比過去一年最高的收盤低 15% 以上才列；回到 15% 以內，這一塊就收起來。</dd>'
          f'<dt>選什麼</dt><dd>和新飆股同一批股票（{L.get("n_el") or "—"} 檔：近 20 日平均成交值 1,000 萬以上、市值 40 億以上、上市滿 60 個交易日），'
          '四個都要符合：離自己 52 週高點的跌幅不到大盤的一半；強度 90 以上（漲勢勝過 90% 的股票）；'
          '收盤在 150 日、200 日線上，而且 200 日線比一個月前高；最新一季 EPS 或近 3 個月營收比去年多 25% 以上。離自己高點最近的排上面。</dd>'
          '<dt>位置</dt><dd>書上的買點：打底中＝還沒到；準備好、今天突破、突破後仍在買點＝到了；樞紐＝要突破的價位，停損＝書上的停損價。</dd>'
          '<dt>過去照做</dt><dd>這份名單沒有拿過去的資料試算過；書上其他的選股和買法在台股試過，都沒有贏新飆股。'
          f'{_e(_md("2026-11-21"))} 起每週記下來，經過三次大盤修正、每次都看完之後半年的漲跌，才知道比大盤好不好。</dd></dl>')
    return ('<section class="sec pkcard pkcx" id="pk-lead" data-nav="修正中強勢股">'
            f'<h2 class="pkh"><i class="pkdot"></i>大盤修正中的強勢股<span class="sub">只列名單・每週記下來</span>'
            f'<span class="pkst{" w" if not rows else ""}">{len(rows)} 檔</span></h2>'
            f'<p class="pkrl">{line}{_e(book)}</p>{body}'
            f'<details class="cfdet pkdet pkrule"><summary>怎麼選、過去照做</summary>{dl}</details></section>')


def sx_start() -> str:
    from . import sxlivespec as SS
    return PC.week_ends("tw", SS.START4, PC.horizon(SS.START4, 1))[0]


def adv_card(k: str, b: dict, evs: list[dict], col: int | None, held: list[dict], todo: list[dict], sc: dict | None = None) -> str:
    nxt = next((e for e in evs if e["k"] == k and e["act"] in ("買進", "調整", "賣出", "換股")), None)
    empty = "這一期沒有部位" + (f'；下一件：{_mdw(nxt["d"])}{nxt["at"]}{nxt["act"]}' if nxt else "") + "。"
    notes = _notes_adv(k, b)
    if sc and sc.get("worse") and sc.get("past"):
        notes.insert(0, f'{sc["past"]}：這次比過去照做最差的一次還差。')
    return _card(k, b.get("name") or k, col, held, todo, evs, _past_adv(b), notes, nxt=next_box(next_lines(evs, k, CFP._ck)), sc=sc,
                 link=f'<a data-go="st" data-at="st-{_e(k)}">規則、逐年報酬與每一筆（研究紀錄）</a>', empty=empty)


def other_line(k: str, b: dict, evs: list[dict], held: list[dict], todo: list[dict]) -> str:
    nx = _next_buys(evs, k, 1)
    e = b.get("exp") or {}
    bits = [f"拿著 {len(held)} 檔" if held else "沒有部位"]
    if todo:
        bits.append(f"待買進 {len(todo)} 檔")
    if nx:
        bits.append(f"下次 {nx}")
    perf = f'每{b.get("unit") or "次"}平均 {_pp(e.get("avg"))}、{e.get("win")}% 賺錢' if e.get("n") else ""
    return (f'<li><a data-to="pk-{_e(k)}"><b>{_e(b.get("name") or k)}</b></a><span>{_e((META.get(k) or {}).get("freq") or "")}</span>'
            f'<em>{"・".join(bits)}</em>' + (f'<i>{_e(perf)}</i>' if perf else "") + '</li>')


def s3_plan(data: dict) -> dict | None:
    for s in ((data.get("strat") or {}).get("list") or []):
        if s.get("key") == "s3":
            return s.get("plan")
    return None


WEEK_N = 5                              # 「這週要做的事」：接下來幾個交易日
_ACT = {"買進": "買", "賣出": "賣", "換股": "換股", "調整": "調整"}


def week_rows(evs: list[dict], d: str | None, main: list[str], n: int = WEEK_N, mk: str = "tw") -> dict:
    """每個市場最上面「這週要做的事」（docs/lab_pick_arch_plan.md 第 3 節、使用者 D4；美股 2026-11-11 補上）：主要策略接下來 n 個交易日
    要做的買賣，和行事曆同一份事件（pickcal）。買的那幾列帶這條策略自己的條件與什麼時候賣（META），不放別的方法的價位；
    還不知道是哪幾檔的（照規則會出新名單的日子）另外一行；美股持股公布財報的日子再一行。mk＝tw 或 spx（交易日照哪個市場）。
    → {"a", "b"（第一天、最後一天）, "rows": [{d, at, k, act, items, note, cond, exit}], "fix": [[策略, [[日期, 開盤/收盤]]]],
       "ern": [[日期, [[代號, 名稱]]]]}。"""
    if not d:
        return {"rows": [], "fix": [], "ern": []}
    days = PC.next_days(mk, d, n)
    a, b = days[0], days[-1]
    ks = set(main)
    from . import ks as KS
    halt = KS.paused()                                    # 策略熔斷暫停中：那條的買進先不做（賣照常）
    rows, fix, ern = [], {}, []
    for e in evs:
        if not a <= e["d"] <= b:
            continue
        if e["k"] == "ern" and e["items"]:
            ern.append([e["d"], [[i["c"], i["n"]] for i in e["items"]]])
            continue
        if e["k"] not in ks:
            continue
        if e["k"] in halt and e["act"] != "賣出":
            continue
        if e.get("proj") and not e["items"]:
            if e["act"] in ("名單", "換股"):
                fix.setdefault(e["k"], []).append([e["d"], e["at"]])
            continue
        if e["act"] not in _ACT:
            continue
        m = META.get(e["k"]) or {}
        buy = e["act"] != "賣出"
        rows.append({"d": e["d"], "at": e["at"], "k": e["k"], "act": e["act"], "items": [[i["c"], i["n"]] for i in e["items"]],
                     "note": e.get("note") or "", "cond": m.get("cond", "") if buy else "", "exit": m.get("exit", "") if buy else ""})
    return {"a": a, "b": b, "rows": rows, "fix": [[k, v] for k, v in fix.items()], "ern": ern}


def eq_mark(c: str, n: str, eq: dict | None) -> str:
    """「這週要做的事」每一檔旁邊的個股報告小標記（docs/lab_eq_request_plan.md 第 3.1 節）：報告（連結）／已申請／要報告（開申請單）。
    eq＝{"rep": eqsite.links(), "req": eqsite.requests_map()}；沒給＝不放。"""
    if eq is None:
        return ""
    from . import eqinbox as I
    k = f"tw:{c}"
    if k in (eq.get("rep") or {}):
        return f'<a class="pkeq" href="rp/tw-{_e(c)}.html">報告</a>'
    if k in (eq.get("req") or {}):
        return '<span class="pkeq">已申請</span>'
    return (f'<a class="pkeq eqreq" href="{_e(I.form_url(c, n))}" target="_blank" rel="noopener" data-eqk="{_e(k)}"'
            ' title="打開申請單，代號已填好，按送出就好">要報告</a>')


def week_box(W: dict, col: dict, eq: dict | None = None, mk: str = "tw", att=None) -> str:
    """week_rows → 一張表（手機變成一列一張），台美同一個寫法。股票可以點（att＝代號 → 連結屬性；預設開台股個股卡）；
    買的那幾檔旁邊放個股報告的小標記（eq_mark，只有台股）。"""
    if not W.get("a"):
        return ""
    att = att or CFP._ck
    def one(c, n, buy):
        a, m = f'<a {att(c)}>{_e(n)}</a>', eq_mark(c, n, eq) if buy else ""
        return f'<span class="nw">{a}{m}</span>' if m else a        # 名字和小標記不拆到兩行
    def its(L, buy=False):
        return "、".join(one(c, n, buy) for c, n in L[:10]) + (f" 等 {len(L)} 檔" if len(L) > 10 else "")
    tr = []
    for r in W["rows"]:
        k = r["k"]
        c = f' style="--c:var(--cfc{col[k]})"' if col.get(k) else ""
        what = (f'<b class="a {"buy" if r["act"] == "買進" else "sell" if r["act"] == "賣出" else ""}">{_ACT[r["act"]]}</b>'
                + (f' {its(r["items"], r["act"] == "買進")}' if r["items"] else "") + (f'<div class="nt">{_e(r["note"])}</div>' if r["note"] else ""))
        tr.append(f'<tr{c}><td class="pkwd">{_e(_mdw(r["d"]))}{_e(r["at"])}</td>'
                  f'<td class="pkwk"><a class="tg" data-to="pk-{_e(k)}">{_e(PC.SHORT.get(k, k))}</a></td><td class="pkwm">{what}</td>'
                  f'<td class="pkwc"><span class="pkwl">條件</span>{_e(r["cond"] or "—")}</td>'
                  f'<td class="pkwx"><span class="pkwl">什麼時候賣</span>{_e(r["exit"] or "—")}</td></tr>')
    body = ('<div class="tw"><table class="sxt pkwt"><thead><tr><th class="l">哪一天</th><th>策略</th><th>做什麼</th><th>條件</th>'
            f'<th>什麼時候賣</th></tr></thead><tbody>{"".join(tr)}</tbody></table></div>') if tr else \
        f'<div class="pkempty">{_e(_md(W["a"]))}～{_e(_md(W["b"]))} 沒有已經知道是哪幾檔的買賣。</div>'
    fx = "".join(f'<span style="--c:var(--cfc{col[k]})"><i></i>{_e(PC.SHORT.get(k, k))} '
                 + "、".join(_e(f"{_mdw(d)}{at}") for d, at in v) + "</span>"
                 for k, v in W["fix"] if col.get(k))
    er = "、".join(f'{_e(_mdw(d))} ' + "、".join(f'<a {att(c)}>{_e(n)}</a>' for c, n in L) for d, L in W.get("ern") or [])
    sub = f'主要 {len(col)} 條策略合併' if len(col) > 1 else "、".join(_e(NAMES.get(k) or PC.SHORT.get(k, k)) for k in col)
    return (f'<section class="sec" id="pk-{mk}-todo" data-nav="這週要做的事"><h2 class="cfh">這週要做的事<span class="sub">'
            f'{_e(_mdw(W["a"]))}～{_e(_mdw(W["b"]))}，{sub}' + ("・美國當地日期" if mk == "us" else "") + f'</span></h2>{body}'
            + (f'<div class="pknx2"><b>會出新名單的日子</b>{fx}</div>' if fx else "")
            + (f'<div class="pknx2"><b>持股公布財報</b><span>{er}</span></div>' if er else "")
            + '<div class="pkwn">條件和什麼時候賣都是那條策略自己的規則；名單上的股票不用等別的買點。</div></section>')


def boom_pos(P: dict | None, X: dict | None = None) -> dict:
    """個股卡「策略」「為什麼選它」段、個股表「策略選到的」要的新飆股持股與待買進：{代號: [{k, n, h, t, y, m?}]}（m＝持股的買進時／現在，sxlive.hold_cmp）。
    X＝boom_box：這一週還在試算時，照規則會買的也列（寫試算、哪天定案）。"""
    out: dict = {}
    if not P:
        return out
    hn = P.get("hold_n") or 60
    for h in P.get("hold") or []:
        t = (f'{_md(h.get("ent"))} 買' + ("（回測）" if h.get("bt") else "")
             + (f' {_tp(h["epx"])}，現在 {_tp(h["px"])}' if h.get("epx") is not None and h.get("px") is not None else "")
             + f'；{_md(h.get("out"))} 開盤賣（抱滿 {hn} 個交易日）')
        out.setdefault(h["c"], []).append({"k": "boom", "n": h.get("n") or h["c"], "h": 1, "t": t, "y": "；".join(h.get("why") or []),
                                           **({"m": h["cmp"]} if h.get("cmp") else {})})   # 個股卡「為什麼選它」：買進時和現在
    for x in P.get("buy") or []:
        if x.get("fill"):
            out.setdefault(x["c"], []).append({"k": "boom", "n": x.get("n") or x["c"], "h": 0,
                                               "t": f'{_md(P.get("next"))} 開盤買（{_md(P.get("wk"))} 的名單）', "y": "；".join(x.get("why") or [])})
    if X and X.get("trial"):
        for r in X.get("rows") or []:
            if r[6] == "b" and r[0] not in out:
                out[r[0]] = [{"k": "boom", "n": r[1], "h": 0, "y": r[4],
                              "t": f'照 {_md(X["last"])} 收盤試算，{_md(X.get("buyd"))} 開盤會買（{_md(X.get("fix"))} 收盤名單定案）'}]
    return out


def tw_view(data: dict, bundle: dict, today: str | None = None) -> dict:
    A = data.get("adv") or {}
    P = data.get("n8")                                    # sxlivespec VER 4：選股頁看 8 格那一本（交易計畫照舊看 R60）
    main, other = tw_keys(A, P)
    book = {b["k"]: b for b in A.get("book") or []}
    cal = PC.tw_events(A, P, s3_plan(data), main + other, today)
    evs = cal["ev"]
    X = boom_box(P) if P else None
    col = {k: i + 1 for i, k in enumerate(main[:8])}
    B = bench("tw")
    from . import ks as KS
    halt = KS.paused()
    W10 = w10() if P else {}
    cards, score = [], []
    for k in main:
        if k == "boom":
            held, todo = boom_rows(P, B)
            cv = P.get("curve") or {}
            sc = score_of(held, curve_stat(cv.get("d"), cv.get("nav"), cv.get("tr")))
            sc["past"], sc["worse"] = past_cmp_curve(sc["live"], ((W10.get("pick") or {}).get("mdd") or {}).get("all"), 2019)
            cards.append(boom_card(P, evs, bundle, X, col[k], held, todo, sc, W10))
            name = NAMES["boom"]
        elif k in book:
            held, todo = adv_rows(A, k, B, cal["d"])
            sc = score_of(held, held_live(held, B, cal["d"]))
            sc["past"], sc["worse"] = past_cmp_adv(book[k], held)
            cards.append(adv_card(k, book[k], evs, col[k], held, todo, sc))
            name = book[k].get("name") or k
        else:
            continue
        if not held:
            sc["next"] = _next_buys(evs, k, 1)
        score.append(dict(sc, k=k, name=name, col=col[k], halt=k in halt))
    others, olist = [], ""
    for k in other:
        if k in book:
            held, todo = adv_rows(A, k, B, cal["d"])
            others.append(adv_card(k, book[k], evs, None, held, todo, score_of(held)))
            olist += other_line(k, book[k], evs, held, todo)
    ks = [[k, PC.SHORT.get(k, k), col.get(k, 0), 1] for k in main] + [[k, PC.SHORT.get(k, k), 0, 0] for k in other]
    return {"d": cal["d"], "end": cal["end"], "ev": _pack(evs), "ks": ks, "hol": holidays("tw", cal["d"], cal["end"]),
            "score": score_box("tw", score, cal["d"], "加權報酬指數（含息）"),
            "todo": week_box(week_rows(evs, cal["d"], main), col, {"rep": data.get("eq") or {}, "req": data.get("eqreq") or {}}),
            "cards": "".join(cards), "lead": lead_box(data.get("lead")), "others": "".join(others), "olist": olist,
            "pos": boom_pos(P, X), "bx": X,
            "names": {k: (NAMES.get(k) or (book.get(k) or {}).get("name") or k) for k in main + other}}


# ── 美股 ───────────────────────────────────────────────────────────────────

def us_card(G: dict, evs: list[dict], qm: dict | None, held: list[dict] | None = None, todo: list[dict] | None = None,
            gone: list[dict] | None = None, sc: dict | None = None) -> str:
    if held is None or todo is None:
        held, todo, gone = us_rows(G)
    R = (qm or {}).get("R") or {}
    sl = ((R.get("sleeve") or {}).get("main")) or {}
    bm = ((R.get("bench") or {}).get("spx_tr")) or {}
    if sl.get("cagr") is not None:
        past = (f'{CPG.yr0(sl.get("a"))} 年起照做一年 <b>{_pc(sl["cagr"])}</b>、最慘時跌 {sl["mdd"] * 100:.0f}%，100 萬變 {sl["m"] * 100:,.0f} 萬'
                + (f'（S&amp;P 500 含息一年 {_pc(bm.get("cagr"))}、最慘時跌 {(bm.get("mdd") or 0) * 100:.0f}%，100 萬變 {(bm.get("m") or 0) * 100:,.0f} 萬）'
                   if bm.get("cagr") is not None else "") + "。")
    else:
        past = "還沒有回測的數字。"
    L = (sc or {}).get("live") or {}
    notes = ["這套規則是看過 2014 年以來的結果才挑的；2026/10/23 起每週照規則記錄"
             + (f'：到 {_md(L.get("d"))} {_pc(L["s"])}' + (f'（S&P 500 含息 {_pc(L["b"])}）' if L.get("b") is not None else "")
                + f'，這次最深跌 {L["mdd"] * 100:.1f}%' if L.get("s") is not None else "") + "。"]
    d8 = ((R.get("desc") or {}).get("drop") or {}).get("8") or {}
    if d8.get("cagr") is not None:
        notes.append(f"賺的集中在少數大漲的股票：拿掉賺最多的 8 檔，一年剩 {_pc(d8['cagr'])}。")
    after = CFP._qm_cands(G)
    if after:
        after = f'<details class="cfdet pkdet"><summary>有空位時依序買：名單前幾名</summary>{after}</details>'
    nf = G.get("nf")
    empty = f'下一份名單 {_mdw(nf)}收盤出來。' if nf else "還沒有每週紀錄。"
    return _card("qm", NAMES["qm"], 1, held, todo, evs, past, notes, nxt=next_box(next_lines(evs, "qm", lambda c: CFP._ua(c, G))),
                 after=after, empty=empty, sc=sc, gone=gone_line(gone or []))


def us_view(data: dict, bundle: dict, today: str | None = None) -> dict:
    G = CFP.us_state(bundle or {})
    qm = (bundle or {}).get("qm") or {}
    if not G.get("on") or not G.get("n"):
        return {"err": G.get("why") or "美股強勢品質股的每週紀錄還沒產生", "ks": [], "ev": []}
    cal = PC.us_events(G, qm.get("C"), today)
    uc = None
    try:
        from . import uscardpage as UCP
        uc = UCP.build(G, qm.get("C") or {}, cash=False, fin=qm.get("F"))
    except Exception as e:                                # noqa: BLE001 —— 卡片算不出來：股票照舊連 Yahoo Finance
        print(f"[選股] 美股個股卡算不出來：{type(e).__name__}: {e}")
    G["uc"] = set((uc or {}).get("s") or ())
    held, todo, gone = us_rows(G, bench("us"))
    cv = (qm.get("L") or {}).get("curve") or {}
    sc = score_of(held, curve_stat(cv.get("d"), cv.get("nav"), cv.get("spx")))
    sl = (((qm.get("R") or {}).get("sleeve") or {}).get("main")) or {}
    sc["past"], sc["worse"] = past_cmp_curve(sc["live"], sl.get("mdd"), CPG.yr0(sl.get("a")) if sl.get("a") else None)
    if not held:
        sc["next"] = _next_buys(cal["ev"], "qm", 1)
    from . import ks as KS
    score = [dict(sc, k="qm", name=NAMES["qm"], col=1, halt="qm" in KS.paused())]
    att = lambda c: CFP._ua(c, G)                         # noqa: E731
    return {"d": cal["d"], "end": cal["end"], "ev": _pack(cal["ev"]), "ks": [["qm", PC.SHORT["qm"], 1, 1], ["ern", PC.SHORT["ern"], 0, 1]],
            "hol": holidays("spx", cal["d"], cal["end"]), "score": score_box("us", score, cal["d"], "S&P 500"),
            "todo": week_box(week_rows(cal["ev"], cal["d"], ["qm"], mk="spx"), {"qm": 1}, None, mk="us", att=att),
            "cards": us_card(G, cal["ev"], qm, held, todo, gone, sc), "uc": uc,
            "names": {"qm": NAMES["qm"], "ern": "持股的財報日"}}


# ── 共用 ───────────────────────────────────────────────────────────────────

def _pack(evs: list[dict]) -> list:
    """事件 → 頁面的緊湊陣列：[日期, 開盤/收盤, 策略, 動作, [[代號, 名稱]], 說明, 推算(1/0)]。"""
    return [[e["d"], e["at"], e["k"], e["act"], [[i["c"], i["n"]] for i in e["items"]], e.get("note") or "", 1 if e.get("proj") else 0]
            for e in evs]


def holidays(mk: str, a: str | None, b: str | None) -> list[str]:
    """月曆範圍內休市的平日（a 那個月的 1 日到 b）。"""
    if not a or not b:
        return []
    from datetime import date, timedelta
    x, end, out = date.fromisoformat(a[:8] + "01"), date.fromisoformat(b), []
    while x <= end:
        if x.weekday() < 5 and PC._closed(mk, x):
            out.append(x.isoformat())
        x += timedelta(days=1)
    return out


def build(data: dict, bundle: dict | None, today: str | None = None) -> dict:
    """→ D.pick：{"tw": {...}, "us": {...}}；每個市場各自 try，算不出來只寫那一頁「還沒算出來」。"""
    from ..clock import today_tw
    today = today or today_tw().isoformat()
    out: dict = {}
    for mk, fn in (("tw", tw_view), ("us", us_view)):
        try:
            out[mk] = fn(data, bundle or {}, today)
        except Exception as e:                            # noqa: BLE001
            print(f"[選股] {mk} 算不出來：{type(e).__name__}: {e}")
            out[mk] = {"err": f"{type(e).__name__}: {e}", "ks": [], "ev": []}
    return out


CSS = r"""
/* 選股頁（pickpage.py；docs/lab_pick_page_plan.md）：策略身分色＝--cfc1～8（page.py 的 :root，深色另一組） */
.pkcalw{border:1px solid var(--line);border-radius:14px;padding:12px 14px 14px;margin:0 0 14px}
.pkct{display:flex;flex-wrap:wrap;align-items:center;gap:8px 12px;margin:0 0 10px}
.pkks{display:flex;flex-wrap:wrap;gap:6px;align-items:center}
.pkk{display:inline-flex;align-items:center;gap:6px;font:inherit;font-size:13px;padding:3px 10px;border-radius:999px;border:1px solid var(--line2);background:var(--bg);color:var(--ink2);cursor:pointer;white-space:nowrap;flex:none;line-height:1.5}
.pkk i{flex:none;width:9px;height:9px;border-radius:50%;background:var(--c,var(--mut2))}
.pkk.off{opacity:.45}.pkk.off i{background:none;box-shadow:inset 0 0 0 1.5px var(--c,var(--mut2))}
.pkk.pkmo{border-style:dashed}
.pkmn{display:flex;align-items:center;gap:6px;margin-left:auto}
.pkmn button{font:inherit;font-size:16px;width:30px;height:30px;border-radius:8px;border:1px solid var(--line2);background:var(--bg);color:var(--ink);cursor:pointer}
.pkmn button:disabled{opacity:.35;cursor:default}.pkmn b{font-size:15px;min-width:7.5em;text-align:center}
.pkms{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:14px}
@media (max-width:899px){.pkms{grid-template-columns:minmax(0,1fr)}.pkms>.pkm+.pkm{display:none}}
.pkm h4{font-size:14px;margin:0 0 4px;color:var(--ink2)}
.pkg{display:grid;grid-template-columns:repeat(5,minmax(0,1fr));gap:3px}
.pkg .pkw{font-size:12px;color:var(--mut);text-align:center;padding:2px 0}
.pkd{min-height:74px;border-radius:8px;background:var(--card2);padding:3px 4px;font-size:12px;cursor:pointer;border:1.5px solid transparent;min-width:0;overflow:hidden}
.pkd.blank{background:none;cursor:default}.pkd.past{opacity:.45;cursor:default}
.pkd.hol{background:repeating-linear-gradient(135deg,var(--line) 0 2px,transparent 2px 7px);cursor:default}
.pkd.today{border-color:var(--ink2)}.pkd.sel{border-color:var(--acc);background:var(--hlcol)}
.pkd .pkn{font-weight:700;font-size:12.5px;color:var(--ink2);display:flex;align-items:center;gap:3px}
.pkd .pkn span{font-weight:400;font-size:11px;color:var(--mut)}
.pkdots{display:inline-flex;gap:2px;margin-left:auto}.pkdots i{width:7px;height:7px;border-radius:50%;background:var(--c,var(--mut));opacity:.85}
.pke{display:flex;align-items:flex-start;gap:3px;line-height:1.35;margin-top:2px;border-left:3px solid var(--c,var(--mut));padding-left:3px;min-width:0}
.pke b{flex:none;font-size:11.5px;color:var(--ink)}
.pke span{color:var(--ink);overflow:hidden;display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;word-break:break-all}
.pke.ern span{color:var(--mut)}.pke.mine{border-left-style:dashed}
.pke.pkplus{color:var(--mut);font-size:11px;border:0}
@media (max-width:520px){.pkd{min-height:56px;padding:2px 3px}.pke{margin-top:1px;padding-left:2px;border-left-width:2px}.pke b{font-size:11px}
 .pke span{-webkit-line-clamp:1;font-size:11px;white-space:nowrap;text-overflow:ellipsis;display:block}.pkdots i{width:6px;height:6px}}
.pkday{margin:12px 0 0;border-top:1px solid var(--line);padding-top:10px}
.pkday h4{font-size:14.5px;margin:0 0 6px}
.pkdl2{list-style:none;margin:0;padding:0}
.pkdl2 li{display:grid;grid-template-columns:3.2em auto minmax(0,1fr);gap:2px 8px;align-items:baseline;font-size:13.5px;padding:5px 0;border-top:1px solid var(--line)}
.pkdl2 li:first-child{border-top:0}
.pkdl2 .at{color:var(--mut);font-size:12.5px}
.pkdl2 .tg{font-size:12px;padding:0 7px;border-radius:999px;border:1px solid var(--c,var(--mut));color:var(--c,var(--mut));white-space:nowrap}
.pkdl2 .tx b.a{font-weight:700;margin-right:4px}.pkdl2 .tx b.buy{color:var(--gain)}.pkdl2 .tx b.sell{color:var(--loss)}
.pkeq{font-size:11px;margin-left:3px;padding:0 5px;border-radius:999px;border:1px solid var(--line2);color:var(--mut);white-space:nowrap;vertical-align:1px}
a.pkeq{color:var(--acc);cursor:pointer}
.pkdl2 .tx a{color:var(--ink);cursor:pointer}.pkdl2 .tx a:hover{color:var(--acc)}.pkdl2 .tx .nt{color:var(--mut);font-size:12.5px}
.pknx2{display:flex;flex-wrap:wrap;gap:4px 14px;font-size:12.5px;color:var(--ink2);margin:10px 0 0;padding-top:8px;border-top:1px solid var(--line)}
.pknx2 b{color:var(--ink);font-weight:700;margin-right:2px}.pknx2 i{display:inline-block;width:8px;height:8px;border-radius:50%;background:var(--c,var(--mut));margin-right:4px}
@media (max-width:520px){.pkdl2 li{grid-template-columns:3em minmax(0,1fr)}.pkdl2 .tg{grid-column:2;justify-self:start}.pkdl2 .tx{grid-column:2}}
.pkag{margin:14px 0 0}.pkag h4{font-size:14.5px;margin:0 0 4px}
.pkagd{margin:8px 0 0}.pkagd>b{font-size:13.5px}.pkagd>b span{font-weight:400;color:var(--mut);font-size:12.5px;margin-left:4px}
.pklg{display:flex;flex-wrap:wrap;gap:4px 14px;font-size:12px;color:var(--mut);margin:8px 0 0}
.pklg i.pkdl{display:inline-block;width:7px;height:7px;border-radius:50%;background:var(--mut);margin-right:5px}
.pkcard{border:1px solid var(--line);border-left:4px solid var(--pkc,var(--line2));border-radius:14px;padding:12px 14px 14px;margin:0 0 14px}
.pkh{font-size:18px;margin:2px 0 8px;display:flex;align-items:center;gap:8px;flex-wrap:wrap}
.pkh .pkdot{width:11px;height:11px;border-radius:50%;background:var(--pkc,var(--mut2))}
.pkh .sub{font-size:12.5px;font-weight:400;color:var(--mut)}
.pkdl{display:grid;grid-template-columns:5.2em minmax(0,1fr);gap:6px 12px;margin:0 0 6px;font-size:13.5px;line-height:1.65;max-width:880px}
.pkdl dt{color:var(--mut);font-size:12.5px;padding-top:2px}.pkdl dd{margin:0;color:var(--ink2)}.pkdl dd b{color:var(--ink)}
.pknx{display:block;color:var(--ink);font-size:13px;margin-top:2px}
.pkhalt{max-width:880px;margin:6px 0 10px;padding:8px 12px;border-radius:10px;font-size:13.5px;background:var(--card2);border-left:4px solid var(--acc)}
.pkgr{max-width:880px}.pkempty{font-size:13.5px;color:var(--ink2);background:var(--card2);border-radius:10px;padding:8px 12px;margin:8px 0;max-width:880px}
.pkdet{margin:10px 0 0}.pkdet>summary,.pkox>summary,.pkcard .cfsxo>summary{width:auto}.pkagm{margin:10px 0 0}.pktr{margin:8px 0 0;max-width:880px}
.pklk{margin:10px 0 0;font-size:13px}.pklk a{color:var(--acc);cursor:pointer}
.pkol{list-style:none;margin:0 0 10px;padding:0;max-width:880px}
.pkol li{display:grid;grid-template-columns:minmax(0,11em) 4.5em minmax(0,1fr);gap:2px 10px;font-size:13.5px;padding:7px 0;border-top:1px solid var(--line)}
.pkol li a{color:var(--ink);cursor:pointer}.pkol li span{color:var(--mut);font-size:12.5px}.pkol li em{font-style:normal;color:var(--ink2)}
.pkol li i{grid-column:3;font-style:normal;color:var(--mut);font-size:12.5px}
.pkox>summary{cursor:pointer;font-size:15px;font-weight:700;margin:6px 0 8px}
.pkox .pkcard{margin-top:10px}
@media (max-width:640px){.pkdl{grid-template-columns:minmax(0,1fr);gap:0}.pkdl dt{padding-top:6px}
 .pkol li{grid-template-columns:minmax(0,1fr) auto}.pkol li em,.pkol li i{grid-column:1/-1}}
/* 這週要做的事（week_box；docs/lab_pick_arch_plan.md 第 3 節）：手機一列一張 */
.pkwt{max-width:980px}.pkwt td{vertical-align:top;text-align:left;white-space:normal;font-size:13.5px;line-height:1.6}
.pkwt td.pkwd{white-space:nowrap;font-weight:700;color:var(--ink)}.pkwt .pkwl{display:none}
.pkwt .tg{font-size:12px;padding:0 7px;border-radius:999px;border:1px solid var(--c,var(--mut));color:var(--c,var(--mut));white-space:nowrap;cursor:pointer}
.pkwt th{text-align:left}.pkwt .pkwm a{color:var(--ink);cursor:pointer;white-space:nowrap}.pkwt .pkwm a:hover{color:var(--acc)}.pkwt b.a{margin-right:2px}
.pkwt b.buy{color:var(--gain)}.pkwt b.sell{color:var(--loss)}.pkwt .nt{color:var(--mut);font-size:12.5px}
.pkwt td.pkwc,.pkwt td.pkwx{color:var(--ink2);min-width:8em}
.pkwn{font-size:12.5px;color:var(--mut);margin:8px 0 0;max-width:880px}
@media (max-width:640px){.sxt.pkwt,.sxt.pkwt tbody{display:block;width:100%}.sxt.pkwt thead{display:none}
 .sxt.pkwt tr{display:grid;grid-template-columns:auto minmax(0,1fr);gap:3px 10px;padding:9px 2px;border-top:1px solid var(--line)}
 .sxt.pkwt td{display:block;padding:0;border:0;min-width:0}
 .sxt.pkwt td.pkwd{grid-column:1}.sxt.pkwt td.pkwk{grid-column:2;justify-self:start}
 .sxt.pkwt td.pkwm,.sxt.pkwt td.pkwc,.sxt.pkwt td.pkwx{grid-column:1 / -1}
 .pkwt .pkwl{display:inline;color:var(--mut);font-size:12px;margin-right:6px}}
/* 成績單（score_box）、現在拿著／待買進（hold_table、todo_table）：台美同一個寫法（docs/lab_stock_page_plan.md 第 4.1 節）；手機一列一張 */
.pksc,.pkht{max-width:980px}
.pksc td,.pkht td{vertical-align:top;white-space:normal;font-size:13.5px;line-height:1.6}
.pksc td:not(.l),.pkht td:not(.l){text-align:right;white-space:nowrap;font-variant-numeric:tabular-nums}
.pksc th.l,.pksc td.l,.pkht th.l,.pkht td.l{text-align:left}
.pksc b.up,.pkht b.up{color:var(--gain)}.pksc b.dn,.pkht b.dn{color:var(--loss)}
.pksc .tg{font-size:13px;font-weight:700;padding:1px 9px;border-radius:999px;border:1px solid var(--c,var(--mut));color:var(--c,var(--mut));white-space:nowrap;cursor:pointer}
.pkscn .pkst{margin-left:6px}.pksc td.pkscl,.pksc td.pkscp{color:var(--ink2);min-width:8em}
.pksc .pkwl,.pkht .pkwl,.pkht .pkpm{display:none}
.pkht a{color:var(--ink);cursor:pointer}.pkht a:hover{color:var(--acc)}
.pkcd{color:var(--mut);font-size:12px;margin-left:5px;font-variant-numeric:tabular-nums}
.pkbt{display:inline-block;margin-left:5px;padding:0 5px;border-radius:6px;font-size:11px;line-height:1.5;background:var(--card2);color:var(--mut)}
.pkht .pkwhy{max-width:400px;white-space:normal}.pkht td.pkhs{min-width:9em;color:var(--ink2)}
.pkh .pkst{font-weight:400}.pkgone a{color:var(--ink);cursor:pointer}.pkgone a:hover{color:var(--acc)}
.pktodo a{color:var(--ink);cursor:pointer}.pktodo a:hover{color:var(--acc)}
.pkslot span.pkslr{font-weight:700}.pkslot span.pkslr.up{color:var(--gain)}.pkslot span.pkslr.dn{color:var(--loss)}
@media (max-width:640px){.sxt.pksc,.sxt.pksc tbody,.sxt.pkht,.sxt.pkht tbody{display:block;width:100%}.sxt.pksc thead,.sxt.pkht thead{display:none}
 .sxt.pksc tr,.sxt.pkht tr{display:grid;grid-template-columns:minmax(0,1fr) auto;gap:2px 10px;padding:9px 2px;border-top:1px solid var(--line)}
 .sxt.pksc td,.sxt.pkht td{display:block;padding:0;border:0;min-width:0;text-align:left;white-space:normal}
 .pksc .pkwl,.pkht .pkwl{display:inline;color:var(--mut);font-size:12px;margin-right:6px}
 .sxt.pkht td.pkhn{grid-area:1/1}.sxt.pkht td.pkhr{grid-area:1/2;text-align:right;font-size:15px}
 .sxt.pkht td.pkhb{grid-area:2/1}.sxt.pkht td.pkhm{grid-area:2/2;text-align:right}
 .sxt.pkht td.pkhp{display:none}.pkht .pkpm{display:inline}.sxt.pkht td.pkhs{grid-column:1 / -1}.pkht .pkwhy{max-width:none}
 .sxt.pktd td.pkhn,.sxt.pktd td.pkhb,.sxt.pktd td.pkhs{grid-area:auto;grid-column:1 / -1}
 .sxt.pkht tr.pknew td.pkhm{display:none}
 .sxt.pksc td.pkscn{grid-column:1 / -1}.sxt.pksc td.pkscq,.sxt.pksc td.pkscb{grid-column:1}
 .sxt.pksc td.pksca,.sxt.pksc td.pkscd{grid-column:2;text-align:right}.sxt.pksc td.pkscl,.sxt.pksc td.pkscp{grid-column:1 / -1}}
/* 新飆股卡片 v2（docs/lab_boom_v2_plan.md 第 8 節） */
.pktodo{background:var(--card2);border-radius:12px;padding:10px 14px;margin:2px 0 12px;max-width:880px}
.pktodo h3{font-size:15px;margin:0 0 6px}.pktodo h3 .sub{font-size:12.5px;font-weight:400;color:var(--mut);margin-left:6px}
.pktl{display:grid;grid-template-columns:8.6em minmax(0,1fr);gap:2px 10px;font-size:13.5px;padding:3px 0;line-height:1.6}
.pktl span:first-child{color:var(--ink2);white-space:nowrap}.pktl b.up{color:var(--gain)}.pktl b.dn{color:var(--loss)}
.pkmine{max-width:880px;margin:0 0 10px}.pkmh{font-size:13px;color:var(--mut);margin:0 0 8px}
.pkmr{border-top:1px solid var(--line);padding:7px 0;font-size:13.5px}.pkmr:first-of-type{border-top:0}
.pkma{display:flex;align-items:center;gap:6px;flex-wrap:wrap}.pkma a{color:var(--ink);cursor:pointer}
.pkma .r{margin-left:auto;font-weight:700;font-variant-numeric:tabular-nums}.pkma .r.up{color:var(--gain)}.pkma .r.dn{color:var(--loss)}
.pkrm{font:inherit;font-size:12px;border:1px solid var(--line2);background:var(--bg);color:var(--mut);border-radius:8px;padding:1px 8px;cursor:pointer}
.pkmb2{display:flex;flex-wrap:wrap;gap:4px 12px;align-items:center;margin-top:3px;font-size:12.5px;color:var(--ink2)}
.pkmb2 label{display:inline-flex;align-items:center;gap:4px;color:var(--mut)}
.pkin{font:inherit;font-size:13px;padding:2px 6px;border:1px solid var(--line2);border-radius:6px;background:var(--bg);color:var(--ink);width:9.5em}
.pkin[type=number]{width:6.5em}.pkms2{color:var(--ink2)}
.pkslots{display:grid;grid-template-columns:repeat(8,minmax(0,1fr));gap:6px;max-width:880px;margin:2px 0 6px}
.pkslot{border:1px solid var(--line2);border-radius:8px;padding:5px 7px;min-width:0;background:var(--bg);line-height:1.35}
.pkslot b{display:block;font-size:13px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}.pkslot b a{color:var(--ink);cursor:pointer}
.pkslot span{display:block;font-size:11.5px;color:var(--mut);white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.pkslot.b{border-color:var(--gain);background:var(--gainbg)}.pkslot.b span{color:var(--gain);font-weight:700}.pkslot.h{background:var(--card2)}
.pkslot.e{border-style:dashed;display:flex;align-items:center;justify-content:center;min-height:42px}
.pksltx{font-size:13px;color:var(--ink2);margin:0 0 10px;max-width:880px;line-height:1.7}
.pkqrule{font-size:13.5px;color:var(--ink2);margin:0 0 6px;max-width:880px;line-height:1.7}.pkqrule b{color:var(--ink)}
.pkno{display:inline-block;min-width:22px;height:20px;line-height:18px;padding:0 4px;box-sizing:border-box;text-align:center;border-radius:10px;border:1px solid var(--line2);
 font-size:11.5px;font-weight:700;color:var(--mut);margin-right:5px;font-variant-numeric:tabular-nums;vertical-align:1px}
.pkno.b{background:var(--gain);border-color:var(--gain);color:#fff}
.pkt tr.pkgh td{padding:12px 4px 4px;font-size:12.5px;font-weight:700;color:var(--ink);border-bottom:1px solid var(--line2)}
.pkt tr.pkgh td span{font-weight:400;color:var(--mut);margin-left:8px}
.pkt tr.pkcut td{padding:9px 4px;border-top:2px dashed var(--ink2);font-size:12.5px;color:var(--ink2);line-height:1.65;white-space:normal}
.pkt tr.pkcut b{color:var(--ink)}.pkt tr.pkcut .pkcw{display:block;color:var(--mut)}
.pkqm{font:inherit;font-size:13px;margin:8px 0 0;padding:4px 12px;border-radius:8px;border:1px solid var(--line2);background:var(--bg);color:var(--acc);cursor:pointer}
.pkt{max-width:880px}.pkt td{vertical-align:top}.pkt .pkwhy{max-width:420px}
.pkst{display:inline-block;padding:0 7px;border-radius:8px;font-size:12px;white-space:nowrap;background:var(--card2);color:var(--ink2)}
.pkst.b{background:var(--gainbg);color:var(--gain);font-weight:700}.pkst.h{background:var(--hlbg);color:var(--accd);font-weight:700}.pkst.w{color:var(--mut)}
.pkst.s{background:var(--lossbg);color:var(--loss);font-weight:700}
.pkmk{display:inline-flex;gap:4px}
.pkmb{font:inherit;font-size:12px;padding:2px 8px;border-radius:8px;border:1px solid var(--line2);background:var(--bg);color:var(--ink2);cursor:pointer;white-space:nowrap}
.pkmb.on{background:var(--acc);border-color:var(--acc);color:#fff}.pkmb.b.on{background:var(--gain);border-color:var(--gain)}
.pknw{font-size:13px;color:var(--ink2);background:var(--card2);border-radius:10px;padding:8px 12px;margin:10px 0 0;max-width:880px;line-height:1.7}
.pkrh{font-size:14px;margin:8px 0 4px}.pkrl{font-size:13px;color:var(--ink2);margin:8px 0 0;max-width:880px;line-height:1.7}
.pkrl a{color:var(--acc);cursor:pointer}.pkrule{margin:10px 0 0}
@media (max-width:640px){.pktl{grid-template-columns:minmax(0,1fr);gap:0}.pktl span:first-child{font-size:12.5px;color:var(--mut)}
 .sxt.pkt,.sxt.pkt tbody{display:block;width:100%}.sxt.pkt thead{display:none}
 .sxt.pkt tr{display:grid;grid-template-columns:minmax(0,1fr) auto;gap:4px 10px;padding:9px 2px;border-top:1px solid var(--line)}
 .sxt.pkt td{display:block;padding:0;border:0;min-width:0;text-align:left;white-space:normal}
 .sxt.pkt td.l{grid-column:1;grid-row:1 / span 2}
 .sxt.pkt td.pkstc{grid-column:2;grid-row:1;text-align:right}.sxt.pkt td.pkmc{grid-column:2;grid-row:2;align-self:start}
 .sxt.pkt td.hm{display:none}.pkt .pkwhy{max-width:none}.pkmk{flex-direction:column}
 .pkslots{grid-template-columns:repeat(4,minmax(0,1fr))}
 .sxt.pkt tr.pkgh,.sxt.pkt tr.pkcut{display:block;border-top:0;padding:0}.sxt.pkt tr.pkgh td{padding:12px 2px 4px;border-bottom:0}
 .sxt.pkt tr.pkcut td{padding:9px 2px;border-top:2px dashed var(--ink2)}}
"""

JS = r"""
/* ---------- 選股（pickpage.py；docs/lab_pick_page_plan.md）：台股｜美股＝進場行事曆＋每條策略一張卡；個股＝工具。
   行事曆：事件 [日期, 開盤/收盤, 策略, 動作, [[代號, 名稱]], 說明, 推算] 在這裡畫成月曆（只排週一到週五）、點一天看那天、接下來 4 週清單。 ---------- */
const PICK=D.pick||{};
const PKSY={'名單':'◇','買進':'▲','賣出':'▼','換股':'◆','調整':'●','財報':'○'};
const PKST={};
function pkWd(d){return '日一二三四五六'[new Date(d+'T00:00:00Z').getUTCDay()];}
function pkMd(d){return `${+d.slice(5,7)}/${+d.slice(8,10)}`;}
function pkMdw(d){return `${pkMd(d)}（${pkWd(d)}）`;}
/* 一次只看一個月（手機）而這個月剩不到 5 個交易日：從下個月開始（剩下的幾天在「接下來」清單） */
function pkLeft(P){const d=P.d||'',hol=new Set(P.hol||[]);if(!d)return 0;let n=0,t=Date.UTC(+d.slice(0,4),+d.slice(5,7)-1,+d.slice(8,10));
  for(;;){t+=864e5;const x=new Date(t),ds=x.toISOString().slice(0,10);if(ds.slice(0,7)!==d.slice(0,7))break;const w=x.getUTCDay();if(w&&w<6&&!hol.has(ds))n++;}return n;}
function pkState(mk){const P=PICK[mk]||{};if(!PKST[mk]){const on=new Set((P.ks||[]).filter(x=>x[3]).map(x=>x[0]));
  const d=P.d||'',ms=pkMonths(mk);let m0=d.slice(0,7);if(pkLeft(P)<5&&ms[1])m0=ms[1];
  PKST[mk]={on,more:false,m:m0,sel:null,ag:false};}return PKST[mk];}
function pkCol(mk,k){if(k==='mine')return 'var(--ink)';const x=((PICK[mk]||{}).ks||[]).find(y=>y[0]===k);return x&&x[2]?`var(--cfc${x[2]})`:'var(--mut)';}
function pkShort(mk,k){if(k==='mine')return '我的';const x=((PICK[mk]||{}).ks||[]).find(y=>y[0]===k);return x?x[1]:k;}
/* 自己標「已買」的台股：照新飆股的規則（買進後第 60 個交易日收盤到期、隔天開盤賣）排賣出日（只在這台裝置） */
function pkMineEvs(mk){if(mk!=='tw'||typeof pkMine!=='function')return [];const P=PICK.tw||{},M=pkMine(),out=[];
  Object.entries(M).forEach(([c,m])=>{if(m.s!=='b'||!m.d)return;const s=pkSell(m.d);if(s.out&&s.out>P.d)out.push([s.out,'開盤','mine','賣出',[[c,m.n||c]],`${pkMd(m.d)} 買的，照規則滿 ${(pkBx()||{}).hn||60} 個交易日`,0]);});
  return out;}
function pkEvs(mk){const P=PICK[mk]||{},S=pkState(mk);const A=(P.ev||[]).concat(S.on.has('mine')?pkMineEvs(mk):[]);
  const at={'開盤':0,'':1,'收盤':2};return A.filter(e=>S.on.has(e[2])).sort((a,b)=>a[0]<b[0]?-1:a[0]>b[0]?1:(at[a[1]]??1)-(at[b[1]]??1));}
function pkMonths(mk){const P=PICK[mk]||{};if(!P.d||!P.end)return [];const out=[];let y=+P.d.slice(0,4),m=+P.d.slice(5,7);
  const ey=+P.end.slice(0,4),em=+P.end.slice(5,7);while(y<ey||(y===ey&&m<=em)){out.push(`${y}-${String(m).padStart(2,'0')}`);m++;if(m>12){m=1;y++;}}return out;}
function pkItems(mk,its,n){const us=mk==='us';const a=(its||[]).slice(0,n||8).map(([c,nm])=>us?`<a href="#us=${encodeURIComponent(c)}" data-us="${esc(c)}">${esc(nm)}</a>`:`<a data-c="${esc(c)}" data-co="${esc(c)}">${esc(nm)}</a>`);
  return a.join('、')+((its||[]).length>(n||8)?` 等 ${its.length} 檔`:'');}
const PKAC={'買進':'買','賣出':'賣','換股':'換','調整':'調','財報':'財報','名單':'名單'};
function pkLine(mk,e){const nm=pkShort(mk,e[2]);
  const its=e[4]&&e[4].length?` ${pkItems(mk,e[4])}`:'';
  return `<li style="--c:${pkCol(mk,e[2])}"><span class=at>${esc(e[1]||'')}</span><span class=tg>${esc(nm)}</span><span class=tx><b class="a ${e[3]==='買進'?'buy':e[3]==='賣出'?'sell':''}">${esc(PKAC[e[3]]||e[3])}</b>${its}${e[5]?` <span class=nt>${esc(e[5])}</span>`:''}</span></li>`;}
function pkMonth(mk,ym,evs){const P=PICK[mk]||{},S=pkState(mk),hol=new Set(P.hol||[]),by={};evs.forEach(e=>{(by[e[0]]=by[e[0]]||[]).push(e);});
  const y=+ym.slice(0,4),m=+ym.slice(5,7),n=new Date(Date.UTC(y,m,0)).getUTCDate();let cells='',lead=null;
  for(let d=1;d<=n;d++){const ds=`${ym}-${String(d).padStart(2,'0')}`,wd=new Date(ds+'T00:00:00Z').getUTCDay();if(wd===0||wd===6)continue;
    if(lead===null){lead=wd-1;for(let i=0;i<lead;i++)cells+='<div class="pkd blank"></div>';}
    const es=by[ds]||[],past=ds<=P.d,isH=hol.has(ds);let cls='pkd'+(past?' past':'')+(isH?' hol':'')+(ds===P.d?' today':'')+(S.sel===ds?' sel':'');
    const co=es.filter(e=>e[4].length),dots=[...new Set(es.filter(e=>!e[4].length).map(e=>e[2]))];   /* 有公司的寫公司名；還不知道是哪幾檔的縮成小點 */
    let h=`<div class="${cls}" data-pkd="${ds}"><div class=pkn>${d}${isH?'<span>休市</span>':ds===P.d?'<span>資料日</span>':''}`+
      (dots.length?`<i class=pkdots>${dots.map(k=>`<i style="--c:${pkCol(mk,k)}" title="${esc(pkShort(mk,k))}：照規則會出新名單或換股（還不知道是哪幾檔）"></i>`).join('')}</i>`:'')+`</div><div class=pkev>`;
    co.slice(0,3).forEach(e=>{const n=e[4].map(x=>x[1]),t=n.slice(0,3).join('、')+(n.length>3?` 等 ${n.length} 檔`:'');
      h+=`<div class="pke${e[2]==='ern'?' ern':''}${e[2]==='mine'?' mine':''}" style="--c:${pkCol(mk,e[2])}" title="${esc(pkShort(mk,e[2])+' '+e[3]+'：'+n.join('、'))}"><b>${esc(PKAC[e[3]]||e[3])}</b><span>${esc(t)}</span></div>`;});
    if(co.length>3)h+=`<div class="pke pkplus">+${co.length-3}</div>`;
    cells+=h+'</div></div>';}
  return `<div class=pkm><h4>${y} 年 ${m} 月</h4><div class=pkg>${'一二三四五'.split('').map(w=>`<div class=pkw>${w}</div>`).join('')}${cells}</div></div>`;}
function pkDay(mk,ds,evs){const es=evs.filter(e=>e[0]===ds);
  return `<h4>${pkMdw(ds)}</h4>`+(es.length?`<ul class=pkdl2>${es.map(e=>pkLine(mk,e)).join('')}</ul>`:'<div class=st>這一天沒有排定的事。</div>');}
const PKAG=6;   /* 「接下來」先列 6 天，其餘點「再看」 */
function pkAgenda(mk,evs){const S=pkState(mk),co=evs.filter(e=>e[4].length),all=[...new Set(co.map(e=>e[0]))].sort(),days=all.slice(0,S.ag?40:PKAG);
  /* 只列已經知道是哪幾檔的買賣；還不知道的（照規則會出名單的日子）縮成最下面一行 */
  const fx={};evs.filter(e=>!e[4].length&&(e[3]==='名單'||e[3]==='換股')).forEach(e=>{(fx[e[2]]=fx[e[2]]||[]).push(e[0]);});
  const nx=Object.entries(fx).map(([k,ds])=>`<span style="--c:${pkCol(mk,k)}"><i></i>${esc(pkShort(mk,k))} ${ds.slice(0,3).map(pkMd).join('、')}${ds.length>3?' …':''}</span>`).join('');
  let h=days.length?days.map(d=>`<div class=pkagd><b>${pkMdw(d)}</b><ul class=pkdl2>${co.filter(e=>e[0]===d).map(e=>pkLine(mk,e)).join('')}</ul></div>`).join(''):'<div class=st>接下來還沒有排定要買賣的公司。</div>';
  if(all.length>days.length)h+=`<button type=button class="pkk pkmo pkagm" data-pkag=1>再看 ${Math.min(40,all.length)-days.length} 天</button>`;
  if(nx)h+=`<div class=pknx2><b>會出新名單的日子</b>${nx}</div>`;
  return h;}
function pkCalDraw(mk){const box=$('#pkcal-'+mk);if(!box)return;const P=PICK[mk]||{},S=pkState(mk),ms=pkMonths(mk);if(!ms.length){box.innerHTML='<div class=st>行事曆還沒算出來。</div>';return;}
  if(!ms.includes(S.m))S.m=ms[0];const i=ms.indexOf(S.m),two=matchMedia('(min-width:900px)').matches,step=two?2:1;
  const evs=pkEvs(mk),main=(P.ks||[]).filter(x=>x[3]),oth=(P.ks||[]).filter(x=>!x[3]);
  const chip=x=>`<button type=button class="pkk${S.on.has(x[0])?'':' off'}" data-pkk="${esc(x[0])}" style="--c:${x[0]==='mine'?'var(--ink)':x[2]?`var(--cfc${x[2]})`:'var(--mut)'}" aria-pressed="${S.on.has(x[0])}"><i></i>${esc(x[1])}</button>`;
  const mine=mk==='tw'&&typeof pkMine==='function'&&Object.values(pkMine()).some(m=>m.s==='b');
  if(mine&&S.mineInit!==1){S.on.add('mine');S.mineInit=1;}
  let h=`<div class=pkct><div class=pkks>${main.map(chip).join('')}${mine?chip(['mine','我標已買的',0,1]):''}${oth.length?(S.more?oth.map(chip).join(''):`<button type=button class="pkk pkmo" data-pkmore=1>＋其他 ${oth.length} 條</button>`):''}</div>`+
    `<div class=pkmn><button type=button data-pkm="-1" ${i<=0?'disabled':''} aria-label="上一個月">‹</button><b>${+S.m.slice(5,7)} 月${two&&ms[i+1]?`～${+ms[i+1].slice(5,7)} 月`:''}</b><button type=button data-pkm="1" ${i+step>=ms.length?'disabled':''} aria-label="下一個月">›</button></div></div>`;
  h+=`<div class=pkms>${pkMonth(mk,ms[i],evs)}${ms[i+1]?pkMonth(mk,ms[i+1],evs):''}</div>`;
  h+=`<div class=pklg><span><i class=pkdl></i>小點＝照規則會出新名單或換股的日子（還不知道是哪幾檔），點日子看</span><span>格子裡＝已經知道是哪幾檔的買賣</span></div>`;
  if(S.sel)h+=`<div class=pkday>${pkDay(mk,S.sel,evs)}</div>`;
  box.innerHTML=h;
  const ag=$('#pkag-'+mk);if(ag){ag.innerHTML=pkAgenda(mk,evs);ag.querySelectorAll('[data-pkag]').forEach(b=>b.onclick=()=>{S.ag=true;pkCalDraw(mk);});}
  box.querySelectorAll('[data-pkk]').forEach(b=>b.onclick=()=>{const k=b.dataset.pkk;if(S.on.has(k))S.on.delete(k);else S.on.add(k);pkCalDraw(mk);});
  box.querySelectorAll('[data-pkmore]').forEach(b=>b.onclick=()=>{S.more=true;(P.ks||[]).filter(x=>!x[3]).forEach(x=>S.on.add(x[0]));pkCalDraw(mk);});
  box.querySelectorAll('[data-pkm]').forEach(b=>b.onclick=()=>{const j=Math.max(0,Math.min(ms.length-1,i+(+b.dataset.pkm)*step));S.m=ms[j];pkCalDraw(mk);});
  box.querySelectorAll('[data-pkd]').forEach(c=>{if(c.classList.contains('past')||c.classList.contains('hol')||c.classList.contains('blank'))return;
    c.onclick=()=>{S.sel=S.sel===c.dataset.pkd?null:c.dataset.pkd;pkCalDraw(mk);};});}
function vPick(mk){const P=PICK[mk]||{};let h='';
  if(P.err)h+=`<div class=st>${esc(P.err)}。</div>`;
  else{h+=(P.score||'')+(P.todo||'');
    h+=`<section class="sec" id="pk-${mk}-cal" data-nav="行事曆"><h2 class=cfh>${mk==='tw'?'台股':'美股'}進場行事曆<span class=sub>${P.d?`${pkMd(P.d)} 收盤`:''}${mk==='us'?'・美國當地日期':''}</span></h2>`+
    `<div class=pkcalw><div id="pkcal-${mk}"></div><div class=pkag><h4>接下來</h4><div id="pkag-${mk}"></div></div></div></section>`;
    h+=(P.cards||'')+(P.lead||'');
    if(P.olist)h+=`<section class=sec id="pk-${mk}-o" data-nav="其他策略"><details class=pkox><summary>其他策略（${(P.ks||[]).filter(x=>!x[3]).length} 條，過去成績比上面普通）</summary><ul class=pkol>${P.olist}</ul>${P.others||''}</details></section>`;}
  $('#main').innerHTML=h+`<footer class=cffoot><a data-go="strat">全部策略</a>・<a data-go="plan" data-pm="${mk}">原本的配置</a>・<a href="x9r.html">研究紀錄</a></footer>`;
  pkCalDraw(mk);if(typeof eqMarkSent==='function')eqMarkSent($('#main'));
  $$('#main [data-to]').forEach(a=>a.onclick=e=>{e.preventDefault();const t=document.getElementById(a.dataset.to);const d=t&&t.closest('details');if(d)d.open=true;jump(a.dataset.to);});
  const so=$('#main .cfsxo');if(so)so.addEventListener('toggle',()=>{if(!so.open)return;   /* 另一份飆股名單（只看）：打開才組、才畫 */
    if(!so.dataset.done){so.querySelector('.cfsxob').innerHTML=typeof wlCfg==='function'?wlCfg():'';so.dataset.done=1;}spotDraw();});
  $$('#main .pkdet').forEach(d=>d.addEventListener('toggle',()=>{if(d.open)cfSpot();}));
  if(mk==='tw')pkBoomDraw();}
/* ---------- 新飆股卡片（docs/lab_boom_v2_plan.md 第 8 節；docs/lab_pick_arch_plan.md 第一段、第 9 節）：這週名單（8 格、照規則排隊）、
   自己標的觀察／已買（存在這台裝置的瀏覽器 localStorage，不會上傳）、「我的」。資料＝PICK.tw.bx（pickpage.boom_box）。
   列＝[代號, 名稱, 強度, 上名單週數, 符合哪一條, 收盤, 現況 b/h/w]；hold＝[代號, 名稱, 哪天開盤賣, 這次賣]；書上的買點不放（新飆股不等買點）。 ---------- */
const PKMK='labPickMine',PKBS={all:false};
function pkBx(){return (PICK.tw||{}).bx||null;}
function pkMine(){try{const m=JSON.parse(localStorage.getItem(PKMK)||'{}');return m&&typeof m==='object'?m:{};}catch(e){return {};}}
function pkMineSave(m){try{localStorage.setItem(PKMK,JSON.stringify(m));}catch(e){}}
/* 台股交易日（週末＋證交所休市表）：照規則的賣出日＝買進後第 hn 個交易日收盤到期、隔天開盤賣 */
function pkTd(){const X=pkBx()||{},T=X.td||[];if(pkTd.c)return pkTd.c;const out=[],hol=new Set(T[2]||[]);if(!T[0])return out;
  for(let t=Date.parse(T[0]+'T00:00:00Z'),e=Date.parse(T[1]+'T00:00:00Z');t<=e;t+=864e5){const x=new Date(t),w=x.getUTCDay(),ds=x.toISOString().slice(0,10);if(w&&w<6&&!hol.has(ds))out.push(ds);}
  return pkTd.c=out;}
function pkSell(d){const td=pkTd(),hn=(pkBx()||{}).hn||60,i=td.findIndex(x=>x>=d);return i<0?{}:{due:td[i+hn]||null,out:td[i+hn+1]||null};}
function pkToday(){return new Date(Date.now()+8*3600e3).toISOString().slice(0,10);}
function pkLastTd(d){let r=null;for(const x of pkTd()){if(x<=d)r=x;else break;}return r;}
function pkPx(c){const X=pkBx()||{};const v=(X.px||{})[c];return v==null?null:v;}
function pkMarkBtns(c,n){const m=pkMine()[c]||{};
  return `<span class=pkmk><button type=button class="pkmb${m.s==='w'?' on':''}" data-pkmk="w" data-c2="${esc(c)}" data-n2="${esc(n)}" aria-pressed="${m.s==='w'}">觀察</button>`+
    `<button type=button class="pkmb b${m.s==='b'?' on':''}" data-pkmk="b" data-c2="${esc(c)}" data-n2="${esc(n)}" aria-pressed="${m.s==='b'}">已買</button></span>`;}
function pkMark(c,n,s){const M=pkMine(),X=pkBx()||{};
  if(M[c]&&M[c].s===s)delete M[c];
  else M[c]={s,n,d:s==='b'?(pkLastTd(pkToday())||X.last):X.last,p:pkPx(c)};
  pkMineSave(M);pkBoomDraw();if(typeof pkCalDraw==='function')pkCalDraw('tw');}
function pkSt(r){const X=pkBx()||{};if(r[6]==='h'){const h=(X.hold||[]).find(x=>x[0]===r[0]);
    return h&&h[3]&&h[2]?`<span class="pkst s">${pkMd(h[2])} 開盤賣</span>`:'<span class="pkst h">拿著</span>';}
  return r[6]==='b'?`<span class="pkst b">${pkMd(X.buyd)} 開盤${X.trial?'會':''}買</span>`:`<span class="pkst w">${X.past?'等新名單':'等空位'}</span>`;}
function pkRow(r,no){return `<tr class=pkqr><td class=l>${no?`<span class="pkno${r[6]==='b'?' b':''}">${no}</span>`:''}<a data-c="${esc(r[0])}" data-co="${esc(r[0])}"><b>${esc(r[1])}</b></a> <span class=cd>${esc(r[0])}</span>`+
    `<div class="sm2 pkwhy">${esc(r[4]||'')}</div><div class="sm2 mo">強度 ${f(r[2],0)}・收盤 ${fp(r[5])}</div></td>`+
    `<td class=hm>${f(r[2],0)}</td><td class=hm>${fp(r[5])}</td><td class=pkstc>${pkSt(r)}</td><td class=pkmc>${pkMarkBtns(r[0],r[1])}</td></tr>`;}
/* 8 格（使用者 2026-10-30：名單位置圖「完全看不懂」，改成 8 格＋照規則排隊；docs/lab_pick_arch_plan.md 第 9 節）：
   拿著的（哪天賣）、這次買的（哪天開盤買）、空的；這次要賣的格子讓給這次買的。下面一行：拿著幾檔、要賣的、空幾格、下一次有空格。 */
function pkSlots(X){const R=X.rows||[],B=R.filter(r=>r[6]==='b'),HL=X.hold||[],top=X.top||8,hn=X.hn||60,buy=X.buyd?`${pkMdw(X.buyd)}開盤${X.trial?'會':''}買`:'照規則買';
  const K=HL.filter(h=>!h[3]).sort((a,b)=>String(a[2]).localeCompare(String(b[2]))),SL=HL.filter(h=>h[3]),emp=Math.max(0,top-K.length-B.length);
  const HR=X.hr||{},cell=(k,c,n,t,r)=>`<div class="pkslot ${k}">${c?`<b><a data-c="${esc(c)}" data-co="${esc(c)}">${esc(n)}</a></b>`:''}<span>${t}</span>${r==null?'':`<span class="pkslr ${r>=0?'up':'dn'}">${pctT(r*100,1)}</span>`}</div>`;
  const cells=K.map(h=>cell('h',h[0],h[1],h[2]?`${pkMd(h[2])} 賣`:'拿著',HR[h[0]]))      /* 手機一格約 70px：字要短；拿著的多一行買進後漲跌 */
    .concat(B.map(r=>cell('b',r[0],r[1],X.buyd?`${pkMd(X.buyd)} ${X.trial?'會買':'開盤買'}`:'會買')),Array.from({length:emp},()=>cell('e','','','空')));
  let t;
  if(!K.length&&!SL.length)t=B.length?`<b>從現金開始</b>：${buy} ${B.length} 檔，每檔約 1/${top} 的錢。`:X.past?'從現金開始，等這一週的名單。':'從現金開始，這次沒有要買的。';
  else{t=[K.length?`<b>拿著 ${K.length} 檔</b>`:'',SL.length?`${SL[0][2]?pkMdw(SL[0][2]):''}開盤賣 ${SL.map(h=>esc(h[1])).join('、')}（抱滿 ${hn} 個交易日）`:'',
      X.free>0?`<b>空 ${X.free} 格</b>：${B.length?`${buy} ${B.length} 檔`:X.past?'等這一週的名單':'這次沒有要買的'}`:'<b>沒有空格</b>，這次不買'].filter(x=>x).join('・')+'。';
    if(K.length&&K[0][2])t+=`下一次有空格：${pkMdw(K[0][2])}開盤賣 ${esc(K[0][1])}（抱滿 ${hn} 個交易日）。`;}
  return `<div class=pkslots>${cells.join('')}</div><div class=pksltx>${t}</div>`;}
/* 照規則排隊：順序就是 boom_box 的列（上名單週數少的先、週數一樣比強度）。還在名單上、已經拿著的放最上面一段、不占號碼；
   依上名單週數分段；最後一檔「買」後面一條虛線；預設列到虛線下 3 檔（PKBS.all＝全部）。 */
function pkBxDraw(){const box=$('#pkbx'),X=pkBx();if(!box||!X)return;const R=X.rows||[],H=R.filter(r=>r[6]==='h'),Q=R.filter(r=>r[6]!=='h'),B=Q.filter(r=>r[6]==='b');
  const top=X.top||8,hn=X.hn||60,cut=Q.reduce((k,r,i)=>r[6]==='b'?i+1:k,0),show=PKBS.all?Q.length:Math.min(Q.length,cut+3);
  const nw={};Q.forEach(r=>{nw[r[3]]=(nw[r[3]]||0)+1;});
  const lo=B.length?Math.min(...B.map(r=>r[2]==null?1e9:r[2])):null,S2=lo==null?[]:Q.slice(cut).filter(r=>r[2]!=null&&r[2]>lo);
  const ex=S2.slice().sort((a,b)=>b[2]-a[2]).slice(0,3).map(r=>`${esc(r[1])}（強度 ${f(r[2],0)}、第 ${r[3]} 週）`);
  const cutRow=`<tr class=pkcut><td colspan=5><b>${B.length?(B.length>=top?`${top} 格買滿`:`空的 ${B.length} 格買滿`):X.past&&X.free>0?`這是 ${pkMd(X.d)} 的名單`:X.free>0?'這次沒有要買的':`${top} 格都拿著`}：以下${X.trial?'照試算':''}這次不買。</b>`+
    `等拿著的股票抱滿 ${hn} 個交易日賣掉、空出格子，下一份名單重新排。`+
    (S2.length?`<span class=pkcw>強度比買進的還高、但上名單比較久的有 ${S2.length} 檔，所以排在後面：${ex.join('、')}${S2.length>3?'等':''}。</span>`:'')+'</td></tr>';
  let h='',g=null;
  if(H.length)h+=`<tr class=pkgh><td colspan=5>拿著，還在這週名單上<span>${H.length} 檔・不用再買</span></td></tr>`+H.map(r=>pkRow(r,0)).join('');
  Q.slice(0,show).forEach((r,i)=>{if(i===cut)h+=cutRow;
    if(r[3]!==g){g=r[3];h+=`<tr class=pkgh><td colspan=5>${r[3]<=1?'新上名單':`上名單第 ${r[3]} 週`}<span>${nw[r[3]]} 檔</span></td></tr>`;}
    h+=pkRow(r,i+1);});
  const rest=Q.length-show;
  box.innerHTML=pkSlots(X)+
    `<div class=pkqrule><b>為什麼是這幾檔</b>：照規則排隊，上名單的週數少的排前面（新上名單最前面），週數一樣比強度；有幾格空就買前幾檔，每檔約 1/${top} 的錢、抱 ${hn} 個交易日。</div>`+
    (R.length?`<div class=tw><table class="sxt pkt"><thead><tr><th class=l>排第幾・股票・符合哪一條</th><th class=hm>強度</th><th class=hm>收盤</th><th>現況</th><th>我的</th></tr></thead><tbody>${h}</tbody></table></div>`:'<div class=st>沒有。</div>')+
    (rest>0?`<button type=button class=pkqm data-pkqm=1>看後面 ${rest} 檔</button>`:PKBS.all&&Q.length>cut+3?`<button type=button class=pkqm data-pkqm=0>收起</button>`:'');
  box.querySelectorAll('[data-pkqm]').forEach(b=>b.onclick=()=>{PKBS.all=b.dataset.pkqm==='1';pkBxDraw();
    if(!PKBS.all){const t=$('#pkbxh');if(t&&t.getBoundingClientRect().top<0)t.scrollIntoView();}});}
function pkMineDraw(){const box=$('#pkmine'),X=pkBx();if(!box)return;const M=pkMine(),ks=Object.keys(M);
  if(!ks.length){box.innerHTML=`<div class=pkmh>在名單上按「觀察」或「已買」，會列在這裡（只存在這台裝置的瀏覽器）。</div>`;return;}
  const on=new Set(((X||{}).rows||[]).map(r=>r[0]));
  const L=ks.map(c=>[c,M[c]]).sort((a,b)=>(a[1].s===b[1].s?0:a[1].s==='b'?-1:1)||String(a[1].d).localeCompare(String(b[1].d)));
  const row=([c,m])=>{const px=pkPx(c),r=px!=null&&m.p?px/m.p-1:null,rr=r==null?'':`<span class="r ${r>=0?'up':'dn'}">${pctT(r*100,1)}</span>`;
    let l2='';
    if(m.s==='b'){const s=pkSell(m.d||'');
      l2=`<label>買進日 <input type=date class=pkin data-pkd2="${esc(c)}" value="${esc(m.d||'')}"></label><label>買進價 <input type=number step=any min=0 class=pkin data-pkp2="${esc(c)}" value="${m.p==null?'':m.p}"></label>`+
        `<span class=pkms2>現在 ${fp(px)}${s.out?`・照規則 ${pkMdw(s.out)}開盤賣（${pkMd(s.due)} 收盤滿 ${(X||{}).hn||60} 個交易日）`:''}</span>`;}
    else l2=`<span class=pkms2>${pkMd(m.d)} 標觀察 ${fp(m.p)}，現在 ${fp(px)}・${on.has(c)?'這週還在名單上':'這週不在名單上'}</span>`;
    return `<div class="pkmr ${m.s}"><div class=pkma><a data-c="${esc(c)}" data-co="${esc(c)}"><b>${esc(m.n||c)}</b></a> <span class=cd>${esc(c)}</span>`+
      `<span class="pkst ${m.s==='b'?'b':'w'}">${m.s==='b'?'已買':'觀察'}</span>${rr}<button type=button class=pkrm data-pkrm="${esc(c)}" aria-label="移除">移除</button></div><div class=pkmb2>${l2}</div></div>`;};
  box.innerHTML=`<h3 class=cfh3>我的<span class=sub>只存在這台裝置的瀏覽器・換手機或清除瀏覽資料就不見</span></h3>${L.map(row).join('')}`;
  box.querySelectorAll('[data-pkrm]').forEach(b=>b.onclick=()=>{const M2=pkMine();delete M2[b.dataset.pkrm];pkMineSave(M2);pkBoomDraw();pkCalDraw('tw');});
  box.querySelectorAll('[data-pkd2]').forEach(i=>i.onchange=()=>{const M2=pkMine(),m=M2[i.dataset.pkd2];if(m&&/^\d{4}-\d{2}-\d{2}$/.test(i.value)){m.d=i.value;pkMineSave(M2);pkBoomDraw();pkCalDraw('tw');}});
  box.querySelectorAll('[data-pkp2]').forEach(i=>i.onchange=()=>{const M2=pkMine(),m=M2[i.dataset.pkp2],v=parseFloat(i.value);if(m&&v>0){m.p=v;pkMineSave(M2);pkBoomDraw();}});}
function pkBoomDraw(){pkMineDraw();pkBxDraw();}
document.addEventListener('click',e=>{const b=e.target.closest&&e.target.closest('[data-pkmk]');if(!b)return;e.preventDefault();e.stopPropagation();pkMark(b.dataset.c2,b.dataset.n2,b.dataset.pkmk);},true);
function vPkTw(){vPick('tw');}
function vPkUs(){vPick('us');}
let PKR=0,PKW=innerWidth;addEventListener('resize',()=>{clearTimeout(PKR);PKR=setTimeout(()=>{if((S.tab==='tw'||S.tab==='us')&&(innerWidth>=900)!==(PKW>=900))pkCalDraw(S.tab);PKW=innerWidth;},200);});
"""
