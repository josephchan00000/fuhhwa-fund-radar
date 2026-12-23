"""隱藏頁（盤前・選擇權頁 x9op.html）「策略」分頁最上面的一塊：一份錢當兩份用、疊在台股計畫上的紙上成績。

使用者 2026-12-23：「好 這些都是藏在隱藏頁裡的喔」——只放在這裡，市場頁、選股頁、研究紀錄頁、推播都不出現。
資料：data/lab/cosmos_live.json（scripts/run_cosmoslive.py，txo_data.yml 每天記、只增不改）、cosmos_research.json 的 stack（回測）。
規則 arm/lab/cosmoslivespec.py，規劃 docs/lab_cosmos_plan.md 第 7 節。只讀檔、純呈現。CSS class 一律 cz 開頭。
"""
from __future__ import annotations

import html
import json
from datetime import date
from pathlib import Path

from . import cosmoslivespec as L        # 不能引用 cosmoslive（要 numpy；08:46 那班沒有裝）
from . import cosmospec as S

RES = Path(__file__).resolve().parents[2] / "data" / "lab" / "cosmos_research.json"
STALE = 5                          # 資料比今天舊超過幾個平日就標出來（黃金與公債本來就慢一天）

CSS = (".cz{border:1px solid var(--line);border-radius:14px;padding:14px 15px;margin:0 0 22px;background:var(--card)}"
       ".cz h2{margin:0 0 4px}.cz-lead{margin:0 0 10px;font-size:14px;line-height:1.7;color:var(--ink2)}"
       ".cz-kv{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:6px;margin:0 0 12px}"
       ".cz-kv div{padding:8px 10px;border-radius:10px;background:var(--card2)}"
       ".cz-kv b{display:block;font-size:18px;font-variant-numeric:tabular-nums}.cz-kv span{font-size:12px;color:var(--mut)}"
       ".cz h3{margin:12px 0 4px;font-size:15px}"
       ".cz table{width:100%;border-collapse:collapse;font-size:13.5px}"
       ".cz th,.cz td{padding:6px 4px;border-bottom:1px solid var(--line);text-align:right;font-variant-numeric:tabular-nums}"
       ".cz th{font-size:12px;font-weight:600;color:var(--mut)}.cz th:first-child,.cz td:first-child{text-align:left}"
       ".cz-do{margin:10px 0 0;padding:9px 11px;border-radius:10px;background:var(--card2);font-size:14px;line-height:1.7}"
       ".cz-warn{color:#b45309;font-weight:600}"
       ".cz ul{margin:4px 0 0;padding-left:18px;font-size:13.5px;line-height:1.75;color:var(--ink2)}"
       "@media (min-width:760px){.cz-kv{grid-template-columns:repeat(4,minmax(0,1fr))}}"
       "@media (prefers-color-scheme:dark){.cz-warn{color:#fbbf24}}")


def _read(p: Path) -> dict:
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _p(x, d: int = 1) -> str:
    """有正負號的百分比。"""
    if x is None:
        return "—"
    v = round(x * 100, d)
    return ("−" if v < 0 else "+" if v > 0 else "") + f"{abs(v):.{d}f}%"


def _q(x, d: int = 0) -> str:
    return "—" if x is None else f"{x * 100:.{d}f}%"


def _md(d: str) -> str:
    return f"{int(d[5:7])}/{int(d[8:10])}"


def _gap(a: str, today: str) -> int:
    x, y = date.fromisoformat(a).toordinal(), date.fromisoformat(today).toordinal()
    return sum(1 for k in range(x + 1, y + 1) if date.fromordinal(k).weekday() < 5)


def _trend(up: list | None) -> str:
    """規則看的是漲得有沒有比利息多，沒贏不等於跌。"""
    return "—" if not up else "、".join(n for n, v in zip(("1 個月", "3 個月", "1 年"), up) if v) or "都沒有"


def block(live: dict | None = None, res: dict | None = None, today: str | None = None) -> str:
    live = _read(L.LIVE) if live is None else live
    bt = (_read(RES) if res is None else res).get("stack") or {}
    if today is None:
        from .. import clock
        today = clock.today_tw().isoformat()
    s, h = live.get("sum") or {}, []
    h.append('<section class="cz"><h2>一份錢當兩份用（紙上成績）</h2><p class="cz-lead">台股照現在的交易計畫抱，留兩成現金當保證金，'
             '另外用期貨拿美股兩個指數、美國公債、黃金，合計最多一份錢。<b>只記帳，沒有拿真的錢。</b></p>')
    if not s.get("n") and not s.get("w"):
        h.append(f'<p class="cz-do">從美股 {_md(L.BASE)} 收盤開始記，第一筆還沒進來。</p>')
    else:
        n, mix = s["n"], (s.get("mix") or {}).get(str(L.MAIN_RES)) or {}
        pl, ov = s.get("plan") or {}, s["overlay"]
        kv = [(f"{n}／{L.CHECK} 天", f"{_md(L.BASE)} 起，記到 {_md(s['asof'])}"), (_p(ov["x"]), f"疊上去的部分（占總資金），最多跌 {_q(ov['dd'], 1)}"),
              (_p(pl.get("x")), f"只做台股計畫，最多跌 {_q(pl.get('dd'), 1)}"), (_p(mix.get("x")) if pl else "—", f"合在一起，最多跌 {_q(mix.get('dd'), 1) if pl else '—'}")]
        h.append('<div class="cz-kv">' + "".join(f"<div><b>{html.escape(a)}</b><span>{html.escape(b)}</span></div>" for a, b in kv) + "</div>")
        if _gap(s["asof"], today) > STALE:
            h.append(f'<p class="cz-do cz-warn">資料停在 {_md(s["asof"])}，之後沒有新的。</p>')
        if s.get("stop"):
            h.append('<p class="cz-do cz-warn">疊上去的部分跌超過事先定的上限，先停。</p>')
        g = s.get("goal")
        h.append('<h3>現在拿多少（每 100 萬總資金）</h3><table><tr><th>市場</th><th>現在</th><th>漲贏利息的</th></tr>'
                 + "".join(f"<tr><td>{html.escape(S.NAMES[a])}</td><td>{s['w'][a] * 100:.0f} 萬</td><td>{_trend((s.get('up') or {}).get(a))}</td></tr>" for a in L.AS) + "</table>")
        if g:
            mv = [f"{S.NAMES[a]} {s['w'][a] * 100:.0f} 萬換成 {g[a] * 100:.0f} 萬" for a in L.AS if abs(g[a] - s["w"][a]) > 1e-6]
            h.append(f'<p class="cz-do"><b>{_md(s["next"])} 美股收盤要換：</b>{html.escape("；".join(mv))}</p>')
        else:
            h.append('<p class="cz-do">現在不用換。每週最後一個交易日收盤後看一次；漲贏利息的愈多、波動愈小，就拿愈多。</p>')
    p = bt.get("plan") or {}
    if p:
        rows = [("只做台股計畫", p["plan"]), ("留兩成現金＋疊加", p["res0.2"]), ("留一成現金＋疊加", p["res0.1"]), ("一直抱著台股", p["hold"])]
        h.append(f'<h3>用過去算的（{p["a"][:4]}/{int(p["a"][5:7])}～{p["b"][:4]}/{int(p["b"][5:7])}）</h3><table><tr><th></th><th>一年平均</th><th>最多跌</th></tr>'
                 + "".join(f"<tr><td>{a}</td><td>{_q(v['cagr'], 1)}</td><td>{_q(v['mdd'], 1)}</td></tr>" for a, v in rows) + "</table>")
    f, m = bt.get("full") or {}, bt.get("d63") or {}
    li = ["台股計畫過去算的數字偏好看，上線後落後大盤，不能當成之後會賺的；這裡只看加了之後差多少。"]
    if f and m:
        li.append(f"疊上去的部分自己：1991 年起一年平均 {_q(f['cagr'], 1)}，最多跌 {_q(f['mdd'])}。2022 年股票和公債一起跌，那年 {_p(f['years'].get('2022'), 0)}。")
        li.append(f"任何 {L.CHECK} 天裡，通常在 {_p(m['p5'], 0)}～{_p(m['p95'], 0)} 之間，{_q(m['lose'])} 的時候是賠的。所以 {L.CHECK} 天只看得出做法有沒有跑對，看不出會不會賺。")
    li.append("五個市場整套做的那一版，事先寫好的 9 條標準過 8 條；最近十年輸給一直抱著台股。帳戶大約要 1,000 萬以上，期貨口數才切得準。")
    h.append("<h3>先知道這些</h3><ul>" + "".join(f"<li>{x}</li>" for x in li) + "</ul></section>")
    return "".join(h)
