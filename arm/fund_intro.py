"""持股介紹（復華基金追蹤版本核心）—— 把 data/funds/{id}.json ＋ config/holding_profiles.json
合成一份『可讀的持股介紹』給 dashboard／報告使用。純讀取、可單測，缺檔即回空、不崩。
"""
from __future__ import annotations

import html
import json
from pathlib import Path

from . import config

ROOT = Path(__file__).resolve().parent.parent
FUNDS_DIR = ROOT / "data" / "funds"
PROFILES = ROOT / "config" / "holding_profiles.json"

GROUP_LABEL = {"global_equity": "全球股票型", "global_balanced": "全球平衡型",
               "global_fof": "全球組合型",
               "tw_equity": "國內股票型", "tw_balanced": "國內平衡型",
               "tw_fof": "台灣智能（組合型）"}


_prof_cache: tuple[float, dict] | None = None   # (mtime, profiles)——render 全程重讀 50 次的熱點


def _clean(name):
    """名稱還原 HTML／XML 實體（`M&amp;G` → `M&G`）；非字串原樣回傳。"""
    return html.unescape(name) if isinstance(name, str) and "&" in name else name


def _profiles() -> dict:
    """holding_profiles.json 以 mtime 快取（審查 2026-07-18：每檔基金 load() 都重解析一次，
    render 一輪約 50 次重複 I/O；檔案變更時 mtime 失效自動重讀，行為不變）。"""
    global _prof_cache
    if not PROFILES.exists():
        return {}
    try:
        mt = PROFILES.stat().st_mtime
        if _prof_cache is not None and _prof_cache[0] == mt:
            return _prof_cache[1]
        d = json.loads(PROFILES.read_text(encoding="utf-8")).get("profiles", {})
        # 鍵一律還原 HTML 實體（`JPMORGAN CHASE &amp; CO` → `& CO`）：復華 xlsx 解析 2026-10-21 前
        # 沒還原實體，舊鍵與新抓的乾淨名稱都要對得上
        d = {_clean(k): v for k, v in d.items()}
        _prof_cache = (mt, d)
        return d
    except Exception:
        return {}


def load(fund_id: str) -> dict | None:
    """讀一檔基金快照，並把每檔持股的『重點標的簡介』掛上去（依原字串精確對應）。"""
    fp = FUNDS_DIR / f"{fund_id}.json"
    if not fp.exists():
        return None
    try:                                    # 空檔/半寫入的壞 JSON 視同缺檔，跳過該檔、不讓整份儀表板崩
        doc = json.loads(fp.read_text(encoding="utf-8"))
    except Exception:
        return None
    profs = _profiles()
    for h in doc.get("top_holdings", []):
        h["name"] = _clean(h.get("name"))    # 舊快照的 `&amp;`（見 _clean）——顯示與查簡介都用乾淨名稱
        p = profs.get(h.get("name")) or {}
        h["intro"] = p.get("intro")
        h["ticker"] = p.get("ticker")
        h["country"] = p.get("country")
        h["url"] = p.get("url")     # 選填：基金型持有的外部資訊頁（鉅亨/MoneyDJ）——
        # 無掛牌代號的共同基金靠名稱搜 Yahoo 必落空（2026-08-12 使用者回報「點進去沒東西」）
    doc["group_label"] = GROUP_LABEL.get(doc.get("group"), doc.get("category") or "")
    return doc


def all_funds() -> list[dict]:
    """依 config/funds.json 的順序回傳所有已抓到的基金持股介紹。"""
    out = []
    for f in config.funds():
        doc = load(str(f["id"]))
        if doc:
            out.append(doc)
    return out


def pending_funds() -> list[dict]:
    """已列入 config 追蹤、但 data/funds 尚無（或壞損）快照的基金——例如新加入的
    台股清單，待本機執行 fetch_holdings 後才有數據。回 [{fund_id, name, group, group_label}]。"""
    out = []
    for f in config.funds():
        if load(str(f["id"])) is None:
            out.append({"fund_id": str(f["id"]), "name": f.get("name") or "",
                        "group": f.get("group"),
                        "group_label": GROUP_LABEL.get(f.get("group"), "")})
    return out


def uncovered_top_holdings(n: int = 10) -> list[dict]:
    """掃所有已抓到的基金快照，回傳「前 n 大持股缺重點標的簡介」的清單
    （2026-07-23 使用者需求：前十大簡介一再漏掉，做成每次可查的防呆）。

    根因：持股在正式區 CI 抓（容器 proxy 擋），每月換持股時新標的名只會出現在
    CI 產出，容器端看不到 → 本地檢查抓不到、漏的簡介直接上線。故此函式供 CI 端
    （daily.yml 建表後）與每日 SOP 兩邊呼叫，任何新標的缺 intro 立刻現形。

    回 [{fund_id, short_name, name, weight, sector}, …]，依「跨幾檔基金出現」排序。
    """
    profs = _profiles()
    have = {k for k, v in profs.items() if (v or {}).get("intro")}
    seen: dict[str, dict] = {}
    for f in config.funds():
        doc = load(str(f["id"]))
        if not doc:
            continue
        short = doc.get("short_name") or doc.get("name") or str(f["id"])
        for h in (doc.get("top_holdings") or [])[:n]:
            name = h.get("name")
            if not name or name in have:
                continue
            slot = seen.setdefault(name, {"name": name, "sector": h.get("sector"),
                                          "funds": [], "count": 0})
            slot["count"] += 1
            if len(slot["funds"]) < 6:
                slot["funds"].append({"fund_id": str(doc.get("fund_id")),
                                      "short_name": short, "weight": h.get("weight")})
    return sorted(seen.values(), key=lambda s: -s["count"])


def uncovered_etf_holdings() -> list[dict]:
    """ETF 持股（`data/etf_holdings.json` 每檔的完整持股）缺標的簡介的清單。

    2026-07-31 使用者「當然要另外補資料啊」後 ETF 持股補到 100%，但守門只有測試的 95% 門檻、
    沒有每日缺口檢查——主動式 ETF 天天換股，2026-10-21 已滑到 97%（72 檔，含本家 00998A 19 檔）。
    與基金前十大同一份缺口檔、同一條 15:33 補簡介迴路。查法同儀表板（`intro_lookup`：
    代號原樣、剝字尾，再用名稱）。回 [{name, ticker, sid, etfs, count, weight}]，
    依「幾檔 ETF 持有」、權重排序；name＝補進 profiles 時用的鍵（快照原字串、已還原實體）。"""
    fp = ROOT / "data" / "etf_holdings.json"
    try:
        doc = json.loads(fp.read_text(encoding="utf-8"))
    except Exception:
        return []
    from . import etfholdings
    idx = intro_index()
    seen: dict[str, dict] = {}
    for code, e in sorted((doc.get("etfs") or {}).items()):
        # 海外檔（00421A 日股）：撞代號的台股名稱先換掉，簡介只比對同國別的海外公司（見 pick_intro）
        ovs = etfholdings.is_overseas(e)
        if ovs:
            e = etfholdings.fix_overseas(e) or e
        country = etfholdings.overseas_country(e) if ovs else None
        for h in (e or {}).get("holdings") or []:
            sid = str(h.get("stock_id") or "").strip()
            nm = _clean(str(h.get("name") or "").strip()) or sid
            tk = norm_ticker(sid)
            if not sid or pick_intro(sid, nm, overseas=ovs, country=country, idx=idx):
                continue
            ov = ovs and etfholdings.bare_code(sid)
            if ov and nm == etfholdings.NAME_TBD:
                # 名稱待補：鍵用「代號（國別股票，名稱待補）」，15:33 班照代號＋國別查公司，
                # 補進 profiles 時鍵寫查到的公司名、ticker 填代號、country 填國別
                nm = f"{sid}（{country or '海外'}股票，名稱待補）"
            slot = seen.setdefault(("@" if ov else "") + tk, {
                "name": nm, "ticker": tk, "sid": sid, "etfs": [], "count": 0, "weight": 0.0,
                **({"country": country or "海外"} if ov else {})})
            if code not in slot["etfs"]:
                slot["etfs"].append(code)
                slot["count"] += 1
            slot["weight"] = round(max(slot["weight"], float(h.get("weight") or 0)), 2)
    return sorted(seen.values(), key=lambda s: (-s["count"], -s["weight"], s["ticker"]))


US_QM_SHOW = 5          # 配置頁美股列出名單前幾名（手上沒有的）；缺口檢查涵蓋同一批（arm/lab/cfgpage.py 也用這個數）


def us_qm_codes(k: int = US_QM_SHOW) -> tuple[list[str], dict]:
    """配置頁美股會列的股票：手上的、下一個交易日要買的、名單前 k 名（手上沒有的）。
    來源＝美股三成每週紀錄 data/lab/ussx_qm_live.json 的 now；→ (代號清單, {代號: 英文公司名})。"""
    try:
        doc = json.loads((ROOT / "data" / "lab" / "ussx_qm_live.json").read_text(encoding="utf-8"))
    except Exception:
        return [], {}
    return qm_codes(doc, k)


def qm_codes(doc: dict | None, k: int = US_QM_SHOW) -> tuple[list[str], dict]:
    """us_qm_codes 的本體：doc＝每週紀錄（美股個股卡的每天資料 arm/lab/uscard.py 也用這一批）。"""
    doc = doc or {}
    n = doc.get("now") or {}
    held = [str(h.get("c") or "") for h in n.get("hold") or []]
    buy = [str(c) for c in n.get("buy") or []]
    have = set(held) | set(buy)
    cand = [str(x.get("c") or "") for x in n.get("list") or [] if str(x.get("c") or "") not in have][:k]
    out = list(dict.fromkeys(c for c in held + buy + cand if c))
    return out, doc.get("names") or {}


def uncovered_us_qm() -> list[dict]:
    """美股三成（美股強勢品質股）在配置頁會列的股票缺簡介的清單（2026-10-24 使用者：「美股那些公司誰知道你是什麼公司…
    台股不都有列嗎？比照著做」）。與基金前十大、ETF 持股同一份缺口檔、同一條 15:33 補簡介迴路；依代號查（`intro_lookup`）。
    回 [{name, ticker}]；name＝每週紀錄的英文公司名（沒有就是代號），補進 profiles 時當鍵、ticker 填代號。"""
    codes, names = us_qm_codes()
    by_tk, by_nm = intro_lookup()
    return [{"name": names.get(c) or c, "ticker": c} for c in codes
            if not (by_tk.get(c) or by_tk.get(c.upper()) or by_nm.get(names.get(c) or ""))]


def top_concentration(doc: dict, n: int = 10) -> float | None:
    """前 n 大持股權重合計（%）。"""
    hs = doc.get("top_holdings") or []
    if not hs:
        return None
    return round(sum(h.get("weight") or 0 for h in hs[:n]), 1)

def norm_ticker(s) -> str:
    """代號正規化：大寫、去空白，並剝掉彭博式交易所字尾（`AMD US`→`AMD`、`8035 JP`→`8035`）。

    ETF 持股快照的海外代號帶交易所碼（US／LN／JP／FP／GR／IM／NA／KS…），
    簡介庫存的是純代號——不正規化的話 `AMD US` 永遠對不到已建好的 `AMD`
    （2026-07-31 實測：光這一條就讓數十檔海外持股的簡介白白落空）。
    """
    t = str(s or "").strip().upper()
    if " " in t:
        head, _, tail = t.rpartition(" ")
        # C1／C2＝陸股通（滬股通／深股通）字尾：`002463 C2` → `002463`
        if head and ((tail.isalpha() and len(tail) <= 3) or tail in ("C1", "C2")):
            return head.strip()
    return t


def intro_lookup() -> tuple[dict, dict]:
    """→ ({ticker: intro}, {name: intro})：供 ETF 持股明細掛標的簡介用。

    簡介庫（`config/holding_profiles.json`）原本是為「基金前十大」而建，鍵是持股原字串；
    ETF 持股用的是股票代號，所以另外以 profile 裡的 `ticker` 建一份索引，兩邊都查。
    代號索引同時收「原樣大寫」與「剝掉交易所字尾」兩種鍵（見 `norm_ticker`），
    查詢端兩種都試一次即可。名稱索引另收一份大寫鍵（同名不同大小寫也對得上）。

    覆蓋率有限——有就顯示、沒有就不留空位，儀表板另標「N 檔附標的簡介」誠實揭露。
    """
    profs = _profiles()
    by_tk, by_nm = {}, {}
    for name, v in profs.items():
        intro = (v or {}).get("intro")
        if not intro:
            continue
        by_nm.setdefault(name.strip(), intro)
        by_nm.setdefault(name.strip().upper(), intro)
        tk = str((v or {}).get("ticker") or "").strip()
        if tk:
            by_tk.setdefault(tk, intro)
            by_tk.setdefault(tk.upper(), intro)
            by_tk.setdefault(norm_ticker(tk), intro)
    return by_tk, by_nm


TW_COUNTRIES = ("台灣", "臺灣")


def intro_index() -> tuple[dict, dict]:
    """→ ({代號: [(國別, 簡介)]}, {名稱: [(國別, 簡介)]})：同 intro_lookup，但每筆帶國別，
    給 pick_intro 分辨「4 碼代號是台股還是日股」（6861＝台股睿生光電／日股 Keyence）。"""
    profs = _profiles()
    by_tk: dict[str, list] = {}
    by_nm: dict[str, list] = {}
    for name, v in profs.items():
        intro = (v or {}).get("intro")
        if not intro:
            continue
        it = (str((v or {}).get("country") or "").strip(), intro)
        for k in {name.strip(), name.strip().upper()}:
            by_nm.setdefault(k, []).append(it)
        tk = str((v or {}).get("ticker") or "").strip()
        if tk:
            for k in {tk, tk.upper(), norm_ticker(tk)}:
                by_tk.setdefault(k, []).append(it)
    return by_tk, by_nm


def pick_intro(sid, name, *, overseas: bool = False, country: str | None = None,
               idx: tuple[dict, dict] | None = None) -> str | None:
    """ETF 持股查簡介（代號原樣 → 剝字尾 → 名稱 → 名稱大寫），**4 碼裸代號加看國別**：
    海外檔（`etfholdings.is_overseas`）的列只配非台灣公司（知道國別時要同國別）、
    台股檔的列只配台灣公司（或沒填國別的）——日股 6861 不會套到台股睿生光電，反過來也一樣。
    帶交易所字尾的代號（`AMD US`）照舊不分國別。"""
    from .etfholdings import bare_code
    by_tk, by_nm = idx or intro_index()
    sid = str(sid or "").strip()
    nm = str(name or "").strip()
    bare = bare_code(sid)

    def ok(c):
        if not bare:
            return True
        tw = c in TW_COUNTRIES
        if overseas:
            return bool(c) and not tw and (not country or c == country)
        return not c or tw

    for lst in (by_tk.get(sid), by_tk.get(norm_ticker(sid)), by_nm.get(nm), by_nm.get(nm.upper())):
        for c, intro in lst or ():
            if ok(c):
                return intro
    return None
