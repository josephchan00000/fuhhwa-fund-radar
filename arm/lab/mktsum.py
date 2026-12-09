"""主頁列印版「市場位階與雷達」用的摘要（2026-12-09 使用者：「每日列印的時候也幫我把市場頁最重要的雷達面向跟重要指標重點列出來」；
選了放在盤勢總覽前面、台股完整重點＋畫面向雷達、美股四個指數各一行）。

市場頁建頁時（heatpage.view 算完、還在那個市場的規格底下）把要印的數字整理成一個小 dict，
正式建頁才寫進 data/lab/heat/mkt_sum.json（台股、美股四個指數各一個鍵）；主頁 printview 只讀這個檔、不重算。
只搬市場頁已經算好的數字，不新增指標、不寫之後會怎樣。
"""
from __future__ import annotations

import html
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "data" / "lab" / "heat" / "mkt_sum.json"
ORDER = ("tw", "spx", "ixic", "ndx", "sox")


def _txt(h: str | None) -> str:
    """市場頁的小標（HTML）→ 純文字：去標籤、還原實體、空白收成一個。"""
    t = html.unescape(re.sub(r"<[^>]+>", " ", h or ""))
    return re.sub(r"\s+", " ", t).strip()


def _r(x, n=1):
    return None if x is None else round(float(x), n)


def summarize(V: dict) -> dict | None:
    """heatpage.view 的結果 → 要印的摘要；要在那個市場的規格底下呼叫（美股 S.use／HP.use_market 裡）。算不出來回 None。"""
    from . import heatpage as HP
    from . import heatspec as S
    if not V.get("asof") or not V.get("dims"):
        return None
    mk = V.get("mk") or ""
    lv = (V.get("ta") or {}).get("lv") or {}
    out: dict = {"mk": mk, "asof": V["asof"], "px": HP.MK["px"].strip(), "close": _r(lv.get("close"), 2),
                 "t": lv.get("t") or V["asof"]}
    out["dims"] = [{"n": S.DSHORT.get(d, L["name"]), "s": _r(L["score"]), "a": _r(L["ago"]), "b": L["band"]}
                   for d, L in V["dims"].items()]
    X = V.get("mpos")
    if X:
        from . import mpos
        v, cal = X["v"], X["cal"]
        idx = [i for i, x in enumerate(v) if x is not None]
        if idx:
            i = idx[-1]
            prev = next((v[j] for j in range(i - 1, -1, -1) if v[j] is not None), None)
            gs = []
            for name, ks in X["items"].items():
                g = X["g"][name][i] if ks else None
                gs.append({"n": name, "s": _r(g), "b": S.band(g) if g is not None else None, "none": not ks})
            out["mpos"] = {"d": cal[i], "v": v[i], "lab": mpos.label(v[i]), "prev": prev,
                           "w4": v[i - 20] if i >= 20 else None, "g": gs}
    nw = (V.get("bottom") or {}).get("now") or {}
    if nw.get("active"):
        a = nw["active"][0]
        out["dd"] = {"peak": a["p"], "pct": _r(100 * a["nowdd"]), "bottom": _txt(HP.bottom_chip(a, mk))}
    elif nw.get("dd60") is not None:
        out["dd"] = {"dd60": _r(100 * nw["dd60"])}
    b = V.get("bubnow")
    if b and V.get("bubblock"):
        from . import bubspec as BS
        out["bub"] = {"L": b["L"], "n": BS.LEVELS[b["L"]]}
    for k, src in (("ind", "indchip"), ("mr", "mrchip")):
        t = _txt(V.get(src))
        if t:
            out[k] = t
    th = []
    for x in ((V.get("sigtoday") or {}).get("thermo") or []):
        vt = x.get("votes") if x.get("pos") and x.get("votes") else None
        n = vt or x.get("n") or {}
        th.append({"n": x["name"], "h": x["h"].replace("看 ", ""), "w": n.get("warn"), "u": n.get("up"),
                   "unit": "個" if vt else "類", "lean": x.get("lean")})
    if th:
        out["th"] = th
    return out


def load(path: Path = OUT) -> dict:
    """讀摘要檔；讀不到回 {}（列印版那一塊就不出現）。"""
    try:
        d = json.loads(path.read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, json.JSONDecodeError):
        return {}


def save(items: dict, path: Path = OUT) -> bool:
    """把這次算的市場（台股或美股四個指數）併進摘要檔，其他市場照舊；內容沒變不改寫。"""
    items = {k: v for k, v in items.items() if v}
    if not items:
        return False
    old = load(path)
    new = {**{k: v for k, v in old.items() if k in ORDER}, **items}
    if new == old:
        return False
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(new, ensure_ascii=False, sort_keys=True, indent=1) + "\n", encoding="utf-8")
    return True
