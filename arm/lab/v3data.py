"""回測 v3 長歷史資料回補（docs/backtest_v3_plan.md 第 10 節）：2013 起、含下市公司、含息、月底官方市值。

另存（不併入 yh／yhl／mkt，日常分析與現有策略的回測期間不受影響）：
  v3px/{代號}        日線（欄式）{"m": tw|tp|tw+tp, "t": [日期], "o", "h", "l", "c", "v", "val": [成交金額]}：證交所、櫃買每日收盤行情，
                     都是當時的成交價（沒有換算配股、減資、股利），含已下市的；2013-01 起、到上一次重找規則的日子（extend_px 接每天的官方分片）
  twii.json          {"q": {日期: [開, 高, 低, 收]}, "m": [已抓月份]}（證交所加權指數每日歷史）
  v3me_tw/{YYYY-MM}  上市月底 {"d": 日期, "s": {代號: [收盤, 發行股數]}}（證交所 MI_INDEX＋MI_QFIIS）
  v3me_tp/{YYYY-MM}  上櫃月底（櫃買日收盤，內含發行股數）
  v3div/{年}         上櫃除權息 [[日, 代號, 前收, 參考價, 現金股利, 每仟股配股]]
  v3eps/{代號}       {"eps": {季底: 單季 EPS}}（FinMind；空的也寫＝查過）
  v3_tr.json         {"q": {日期: 加權報酬指數}, "m": [已抓月份]}
四條線平行（證交所、櫃買、公開資訊觀測站、FinMind），各寫各的檔，都可重跑續補。
2026-12-23 以前的日線是 Yahoo 的：配股、減資有的換算、有的沒換算、有的換兩次，還整天缺 14 個交易日 → 全部換成官方每日行情（一次抓齊約 3,290 天）。
"""
from __future__ import annotations

import threading
import time

from . import market, store

START = "2013-01-01"
CAP_FETCH = 40e8              # EPS（FinMind）與回測面板只用曾經月底市值 ≥40 億者（中型股下限 50 億留緩衝）


def stock(c: str) -> bool:
    return len(c) == 4 and c.isdigit() and not c.startswith("0")


COLS = ("o", "h", "l", "c", "v", "val")


def px_doc(c: str) -> dict | None:
    return store.read("v3px", c)


def px_last() -> str:
    """長歷史日線到哪一天（台積電每天都有成交）。"""
    return ((px_doc("2330") or {}).get("t") or [""])[-1]


def extend_px(until: str) -> int:
    """長歷史日線接上每天的官方分片（data/lab/mkt；含這段期間新上市的），到 until 為止 → 動了幾檔。不發請求。"""
    add: dict[str, list] = {}
    for d, doc in store.load("mkt"):
        for m in ("tw", "tp") if d <= until else ():
            for c, q in (doc.get(f"q_{m}") or {}).items():
                if stock(c) and q and q[3]:
                    add.setdefault(c, []).append((d, m, q))
    n = 0
    for c, rows in sorted(add.items()):
        doc = px_doc(c) or {"m": rows[0][1], "t": [], **{k: [] for k in COLS}}
        last = doc["t"][-1] if doc["t"] else ""
        new = [x for x in rows if x[0] > last]
        for d, m, q in new:
            doc["t"].append(d)
            for i, k in enumerate(COLS):
                doc[k].append(q[i])
            if m not in doc["m"]:                                         # 上櫃轉上市
                doc["m"] += "+" + m
        if new:
            store.write("v3px", c, doc)
            n += 1
    return n


CUTS = {"yh": "2024-10-14", "yhl": "2021-10-14"}      # 每日頁面用的兩份短日線從哪天起（既有策略的回測期間，不要動）


def cut_daily() -> int:
    """從長歷史切出每日頁面用的日線（analyze.Data 每班都讀，讀整份長歷史太慢）：yh＝兩年、yhl＝五年，{"m", "q": {日期: [開, 高, 低, 收, 量, 成交金額]}}，
    到每日分片（mkt）有收盤行情的前一天為止。代號照現有的檔（回測的股票範圍不變）→ 寫了幾檔。"""
    end, n = next(d for d, x in store.load("mkt") if x.get("q_tw") and x.get("q_tp")), 0
    for kind, d0 in CUTS.items():
        for c in store.dates(kind):
            doc = px_doc(c)
            if doc:
                q = {d: [doc[k][i] for k in COLS] for i, d in enumerate(doc["t"]) if d0 <= d < end and doc["c"][i]}
                store.write(kind, c, {"m": doc["m"].split("+")[-1], "q": q})
                n += 1
    return n


def month_ends(cal: list[str], k: int = 3) -> list[tuple[str, list[str]]]:
    """→ [(YYYY-MM, 該月最後 k 個交易日（新到舊）)]，不含本月（還沒過完）。月底那天官方查無時退一天再試。"""
    from .. import clock
    cur = clock.today_tw().isoformat()[:7]
    by: dict[str, list[str]] = {}
    for d in cal:
        by.setdefault(d[:7], []).append(d)
    return [(ym, ds[::-1][:k]) for ym, ds in sorted(by.items()) if ym < cur]


def current_list() -> list[tuple[str, str, float]]:
    """目前上市櫃普通股 [(代號, tw|tp, 市值)]，市值由大到小（最新官方分片：收盤 × 發行股數）。"""
    from . import packtest as PT
    ds = store.dates("mkt")
    q_tw, q_tp, x_tw = {}, {}, {}
    for d in reversed(ds[-15:]):
        doc = store.read("mkt", d) or {}
        q_tw = q_tw or doc.get("q_tw") or {}
        q_tp = q_tp or doc.get("q_tp") or {}
        x_tw = x_tw or doc.get("x_tw") or {}
        if q_tw and q_tp and x_tw:
            break
    out = []
    iss = PT.issued_now(x_tw, ds[-1], ds, lambda x: store.read("mkt", x)) if x_tw else {}
    for c, q in q_tw.items():
        sh = iss.get(c)
        if stock(c) and q and q[3]:
            out.append((c, "tw", q[3] * sh if sh else 0.0))
    for c, q in q_tp.items():
        if stock(c) and q and q[3]:
            out.append((c, "tp", q[3] * q[6] if len(q) > 6 and q[6] else 0.0))
    return sorted(out, key=lambda x: (-x[2], x[0]))


def me_caps() -> dict[str, float]:
    """各代號歷次月底市值的最大值（上市＋上櫃）。"""
    from .packtest import me_load
    mx: dict[str, float] = {}
    for kind in ("v3me_tw", "v3me_tp"):
        for _, doc in me_load(kind):
            for c, (px, sh) in (doc.get("s") or {}).items():
                if px and sh:
                    mx[c] = max(mx.get(c, 0.0), px * sh)
    return mx


# ── 四條線 ───────────────────────────────────────────────────────────

class _Run:
    def __init__(self, budget_s: float):
        self.t0, self.budget = time.time(), budget_s
        self.n: dict[str, int] = {}
        self.lock = threading.Lock()

    def left(self) -> bool:
        return time.time() - self.t0 < self.budget

    def add(self, k: str, v: int = 1) -> None:
        with self.lock:
            self.n[k] = self.n.get(k, 0) + v


def line_twse(R: _Run, mes: list[tuple[str, str]]) -> None:
    """上市月底收盤＋發行股數 → 加權報酬指數 → 除權息 2013–2017。"""
    have = set(store.dates("v3me_tw"))
    for ym, days in mes:
        if ym in have:
            continue
        for d in days:
            if not R.left():
                return
            q, st, _ = market.fetch_part("q_tw", d)
            if not q:
                continue
            x, st2, _ = market.fetch_part("x_tw", d)
            s = {c: [v[3], x[c][1]] for c, v in q.items() if stock(c) and v and v[3] and c in (x or {}) and x[c][1]}
            if len(s) >= 500:
                store.write("v3me_tw", ym, {"d": d, "s": s})
                R.add("me_tw")
                break
            market.log(f"[v3] 上市月底 {ym}（{d}）：價 {st}、股數 {st2}、配對 {len(s)} 檔，不寫入")
    R.add("tr", fill_index(left=R.left))
    if R.left():
        from .collect import backfill_divtw
        R.add("divtw", backfill_divtw((2013, 2014, 2015, 2016, 2017)))


def line_tpex(R: _Run, mes: list[tuple[str, str]]) -> None:
    """上櫃月底收盤＋發行股數 → 上櫃除權息（2013 起每年一請求）。"""
    have = set(store.dates("v3me_tp"))
    for ym, days in mes:
        if ym in have:
            continue
        for d in days:
            if not R.left():
                return
            q, st, _ = market.fetch_part("q_tp", d)
            if not q:
                continue
            s = {c: [v[3], v[6]] for c, v in q.items() if stock(c) and v and v[3] and len(v) > 6 and v[6]}
            if len(s) >= 300:
                store.write("v3me_tp", ym, {"d": d, "s": s})
                R.add("me_tp")
                break
            market.log(f"[v3] 上櫃月底 {ym}（{d}）：{st}、{len(s)} 檔，不寫入")
    from .. import clock
    for y in range(2013, clock.today_tw().year + 1):
        if not R.left():
            return
        if store.read("v3div", str(y)) and y < clock.today_tw().year:
            continue
        rows = market.tpex_exright_year(y)
        if rows:
            store.write("v3div", str(y), {"rows": rows})
            R.add("div_tp")


def line_mops(R: _Run) -> None:
    from .collect import backfill_rev_mops
    R.add("rev", backfill_rev_mops("2012-01", budget_s=max(0.0, R.budget - (time.time() - R.t0))))


def line_finmind(R: _Run, cur: dict[str, float]) -> None:
    """單季 EPS（曾經月底市值 ≥40 億的，市值由大到小）。被限流就停。"""
    mx = me_caps()
    caps = {**{c: v for c, v in mx.items() if v >= CAP_FETCH}, **{c: v for c, v in cur.items() if v >= CAP_FETCH}}
    have = {d for d in store.dates("v3eps")}
    for c in sorted((c for c in caps if stock(c) and c not in have), key=lambda c: -caps[c]):
        if not R.left():
            return
        rows = market.finmind("TaiwanStockFinancialStatements", c, "2012-01-01")
        time.sleep(1.2)
        if rows == market.FINMIND_LIMIT:
            market.log(f"[v3] FinMind 限流（EPS，停在 {c}）")
            return
        if rows is None:
            continue
        store.write("v3eps", c, {"eps": market.fm_eps(rows)})
        R.add("fm_eps")


def _quarters_due() -> list[tuple[int, int]]:
    """法定期限已過的 (年, 季)，2012 起（2012 年是 IFRS 前，抓得到才算）。"""
    from .. import clock
    from .packtest import deadline
    today = clock.today_tw().isoformat()
    out = []
    for y in range(2012, clock.today_tw().year + 1):
        for q, qe in ((1, "03-31"), (2, "06-30"), (3, "09-30"), (4, "12-31")):
            if deadline(f"{y}-{qe}") < today:
                out.append((y, q))
    return out


def line_mops_eps(R: _Run) -> None:
    """公開資訊觀測站綜合損益表彙總：一季、一市場一請求 → v3isq/{年}Q{季} {"sii": {代號: 累計 EPS}, "otc": {...}}。
    彙總表的基本每股盈餘是當年累計值（例：台積電 2014Q4＝10.18＝全年），單季在載入時相減。"""
    from concurrent.futures import ThreadPoolExecutor
    todo = []
    for y, q in _quarters_due():
        doc = store.read("v3isq", f"{y}Q{q}") or {}
        if not (doc.get("sii") and doc.get("otc")):
            todo.append((y, q, doc))
    with ThreadPoolExecutor(max_workers=4) as ex:
        for k in range(0, len(todo), 2):
            if not R.left():
                return
            grp = todo[k:k + 2]
            jobs = {(y, q, m): ex.submit(market.mops_is, m, y, q) for y, q, _ in grp for m in ("sii", "otc")}
            for y, q, doc in grp:
                new = dict(doc)
                for m in ("sii", "otc"):
                    d = jobs[(y, q, m)].result()
                    if d and len(d) >= 200:
                        new[m] = d
                if new != doc:
                    store.write("v3isq", f"{y}Q{q}", new)
                    R.add("is_q")
                else:
                    market.log(f"[v3] 綜合損益彙總 {y}Q{q}：抓不到")
            time.sleep(1.0)


def run(budget_s: float = 2700) -> dict:
    """一輪：四條線平行到時間預算用完，日線接到最新的官方分片。回傳各線本輪新增數。"""
    from .trades import twdays
    R = _Run(budget_s)
    cal = [d for d in twdays() if d >= START]
    mes = month_ends(cal)
    cur = {c: cap for c, _, cap in current_list()}
    market.log(f"[v3] 日曆 {len(cal)} 日、月底 {len(mes)} 個、目前上市櫃 {len(cur)} 檔")
    lines = [threading.Thread(target=line_twse, args=(R, mes)), threading.Thread(target=line_tpex, args=(R, mes)),
             threading.Thread(target=line_mops, args=(R,)), threading.Thread(target=line_finmind, args=(R, cur)),
             threading.Thread(target=line_mops_eps, args=(R,))]
    for t in lines:
        t.start()
    for t in lines:
        t.join()
    R.add("px", extend_px(cal[-1]))
    summ = {"本輪": R.n, "v3px": len(store.dates("v3px")), "月底上市": len(store.dates("v3me_tw")),
            "月底上櫃": len(store.dates("v3me_tp")), "上櫃除權息年": len(store.dates("v3div")),
            "EPS": len(store.dates("v3eps")), "綜合損益彙總季": len(store.dates("v3isq")), "月營收月": len(store.dates("rev")),
            "報酬指數月": len((store.read_json("v3_tr.json", {}) or {}).get("m") or []), "秒": round(time.time() - R.t0)}
    market.log(f"[v3] {summ}")
    return summ

# ── 每日維護（不必另外回補） ─────────────────────────────────────────

def me_from_mkt() -> int:
    """月底市值快照從每日官方分片補（上市 q_tw × x_tw 發行股數、上櫃 q_tp 內含發行股數），不發請求。
    只補「已過完、還沒有快照」的月份；回測 v3 的市值口徑（最近一個月底）每天名單照用。存官方表上的股數，還沒跟上配股的讀的時候才換（packtest.me_load）。"""
    from .. import clock
    cur = clock.today_tw().isoformat()[:7]
    last: dict[str, str] = {}
    for d in store.dates("mkt"):
        last[d[:7]] = d
    n = 0
    have_tw, have_tp = set(store.dates("v3me_tw")), set(store.dates("v3me_tp"))
    for ym, d in sorted(last.items()):
        if ym >= cur or (ym in have_tw and ym in have_tp):
            continue
        doc = store.read("mkt", d) or {}
        q_tw, x_tw, q_tp = doc.get("q_tw") or {}, doc.get("x_tw") or {}, doc.get("q_tp") or {}
        if ym not in have_tw and q_tw and x_tw:
            s = {c: [q[3], x_tw[c][1]] for c, q in q_tw.items() if stock(c) and q and q[3] and len(x_tw.get(c) or []) > 1 and x_tw[c][1]}
            if len(s) >= 500:
                store.write("v3me_tw", ym, {"d": d, "s": s, "src": "mkt"})
                n += 1
        if ym not in have_tp and q_tp:
            s = {c: [q[3], q[6]] for c, q in q_tp.items() if stock(c) and q and q[3] and len(q) > 6 and q[6]}
            if len(s) >= 300:
                store.write("v3me_tp", ym, {"d": d, "s": s, "src": "mkt"})
                n += 1
    return n


INDEX = {"v3_tr.json": "twse_tr_month", "twii.json": "taiex_month"}        # 含息報酬指數、加權指數開高低收：證交所一個月一請求（market 的函式名）


def _index(fn: str, months: list[tuple[int, int]], left=lambda: True) -> int:
    """指數月表補進去；過完的月份抓齊（到那個月最後一個交易日）就記下來不再抓（報酬指數 2003 年才開始，更早查無也算）。→ 新增天數"""
    from .. import clock
    from .trades import twdays
    doc = store.read_json(fn, {}, strict=True) or {}
    ends = {d[:7]: d for d in twdays()}                                                    # 每個月最後一個交易日（2013 年起）
    q, done = dict(doc.get("q") or {}), set(doc.get("m") or [])
    n0, cur = len(q), clock.today_tw().isoformat()[:7]
    for y, m in months:
        ym = f"{y:04d}-{m:02d}"
        rows = getattr(market, INDEX[fn])(y, m) if ym not in done and left() else None
        q.update(rows or {})
        if ym < cur and (rows is not None and y < 2003 or rows and max(rows) >= ends.get(ym, "")):
            done.add(ym)
    if len(q) > n0 or done != set(doc.get("m") or []):
        store.write_json(fn, {"q": q, "m": sorted(done)})
    return len(q) - n0


def backfill_tr(y0: int = 2003, y1: int = 2012) -> int:
    """加權報酬指數往前回補（期貨加碼研究的含息報酬，docs/lab_tilt_plan.md 第 3 節）。→ 新增天數"""
    n = _index("v3_tr.json", [(y, m) for y in range(y0, y1 + 1) for m in range(1, 13)])
    market.log(f"[v3] 加權報酬指數 {y0}～{y1}：新增 {n} 天")
    return n


def fill_index(y0: int = 2013, left=lambda: True) -> int:
    """兩張指數月表從 y0 年 1 月補到這個月。"""
    from .. import clock
    t = clock.today_tw()
    return sum(_index(fn, [(y, m) for y in range(y0, t.year + 1) for m in range(1, 13) if (y, m) <= (t.year, t.month)], left) for fn in INDEX)


def update_tr_recent() -> int:
    """每日維護：兩張指數月表補到官方分片的最新交易日——含息報酬指數給「同期大盤」、加權指數開盤給開盤進場的對照起點。
    只查上個月（還沒標完成時）與本月，一張最多 2 請求；已經到最新交易日就零請求。→ 新增天數
    2026-12-23 以前開盤用 Yahoo 那份只下載過一次的檔，10/14 起沒有開盤，悄悄改用前一天收盤代替。"""
    from datetime import timedelta
    from .. import clock
    ds, cur = store.dates("mkt"), clock.today_tw()
    pm = cur.replace(day=1) - timedelta(days=1)
    return sum(_index(fn, [(pm.year, pm.month), (cur.year, cur.month)]) for fn in INDEX
               if ds and max((store.read_json(fn, {}) or {}).get("q") or {}, default="") < ds[-1])


def twii() -> dict[str, list]:
    """加權指數每天的 [開, 高, 低, 收]（2013 起，證交所）。"""
    return (store.read_json("twii.json", {}) or {}).get("q") or {}


# ── 公司財報分析（docs/lab_company_plan.md 第 3.2 節）：綜合損益＋資產負債彙總的全部科目 ─────────────
FS_PARTS = ("is_sii", "is_otc", "bs_sii", "bs_otc", "cf_sii", "cf_otc")
FS_MIN = 200                       # 一市場一季至少幾家才算抓到（同 EPS）
FS_RE = ((2, 7), (14, 45))         # 法定期限後第 2～7 天、第 14～45 天各再抓一次（補晚報的公司）；2026-11-20 加第一段：
                                   # 期限隔天抓的表常常少一截（2026Q3 上市少 68 家，金控、國巨、致茂、貿聯都在裡面），等兩週太久
FS_FULL = 0.97                     # 一張表的公司數到前一季的這個比例＝到齊（名單用的 sxlive.FULL 是 0.95，這裡嚴一點）
FS_FLOW = ("rev", "cogs", "gp", "opex", "op", "nonop", "pti", "tax", "ni", "nip", "eps",
           "ocf", "icf", "ffc")      # 損益、現金流量：當年累計 → 單季要相減
QEND = {1: "03-31", 2: "06-30", 3: "09-30", 4: "12-31"}


def _fs_todo(today: str) -> list[tuple[int, int, str]]:
    """要抓的 (年, 季, 部件)：法定期限已過而沒有的；期限後 2～7 天、14～45 天兩段裡還沒補抓過的；45 天內公司數還不到前一季的
    FS_FULL＝每天再抓一次。新的季先抓。期限遇假日順延到下一個交易日，天數從順延後那天起算（2027 年 5/15、8/14 是週六：
    照原本的日期算，週一抓的第一份就落在「第 2 天」，要等兩週才補抓）。"""
    from datetime import date, timedelta

    from .. import twholidays
    from .packtest import deadline
    out = []

    def due(y: int, q: int) -> date:
        d = date.fromisoformat(deadline(f"{y}-{QEND[q]}"))
        while d.weekday() >= 5 or twholidays.is_closed(d):
            d += timedelta(days=1)
        return d
    for y, q in sorted(_quarters_due(), reverse=True):
        if y < 2013:
            continue
        doc = store.read("fsq", f"{y}Q{q}") or {}
        at = doc.get("at") or {}
        dl = due(y, q)
        wins = [((dl + timedelta(days=a)).isoformat(), (dl + timedelta(days=b)).isoformat()) for a, b in FS_RE]
        near = today <= wins[-1][1]
        old = (store.read("fsq", f"{y - (q == 1)}Q{(q + 2) % 4 + 1}") or {}) if near else {}
        for p in FS_PARTS:
            if not doc.get(p):
                out.append((y, q, p))
            elif any(lo <= today <= hi and (at.get(p) or "") < lo for lo, hi in wins):     # 每一段各補抓一次
                out.append((y, q, p))
            elif near and len(doc[p]) < FS_FULL * len(old.get(p) or {}) and (at.get(p) or "") < today:
                out.append((y, q, p))
    return out


def update_fs(budget_s: float = 600, workers: int = 4, max_req: int | None = None) -> dict:
    """綜合損益＋資產負債彙總（一季、一市場、一張表一請求；MOPS 一個請求約 1～3 分鐘）→ fsq/{年}Q{季}
    {"is_sii": {代號: {欄位: 值}}, "is_otc", "bs_sii", "bs_otc", "at": {部件: 抓取日}}。損益是當年累計（載入時相減）。
    每日只在法定期限過後補缺（max_req 限制每輪請求數），回補用大預算多輪續跑。"""
    from concurrent.futures import ThreadPoolExecutor, as_completed

    from .. import clock
    today = clock.today_tw().isoformat()
    todo = _fs_todo(today)
    if max_req is not None:
        todo = todo[:max_req]
    st = {"req": 0, "ok": 0, "todo": len(todo)}
    if not todo:
        return st
    t0 = time.time()
    docs: dict[str, dict] = {}
    with ThreadPoolExecutor(max_workers=workers) as ex:
        futs, k = {}, 0

        def submit_next():
            nonlocal k
            if k < len(todo) and time.time() - t0 < budget_s:
                y, q, p = todo[k]
                kind, mkt = p.split("_")
                futs[ex.submit(market.mops_fs, kind, mkt, y, q)] = (y, q, p)
                st["req"] += 1
                k += 1
                return True
            return False
        for _ in range(workers):
            submit_next()
        while futs:
            for fut in as_completed(list(futs)):
                y, q, p = futs.pop(fut)
                try:
                    d = fut.result()
                except Exception as e:                    # noqa: BLE001
                    market.log(f"[fs] {y}Q{q} {p} ✗ {type(e).__name__}: {e}")
                    d = None
                key = f"{y}Q{q}"
                doc = docs.setdefault(key, store.read("fsq", key) or {})
                if d and len(d) >= FS_MIN:
                    old = doc.get(p) or {}
                    doc[p] = {**old, **d}                 # 補抓只增不減（晚報公司加進來）
                    doc.setdefault("at", {})[p] = today
                    store.write("fsq", key, doc)
                    st["ok"] += 1
                else:
                    market.log(f"[fs] {key} {p}：抓不到或太少（{len(d or {})} 家）")
                submit_next()
                break
    market.log(f"[fs] 綜合損益／資產負債彙總：請求 {st['req']}、寫入 {st['ok']}、待抓 {st['todo']}、{time.time() - t0:.0f} 秒")
    return st


@store.memo("fsq")
def load_fs() -> dict[str, dict[str, dict]]:
    """fsq → {代號: {季底: {欄位: 值}}}：損益與現金流量為單季（Q1＝累計、Qn＝累計(n) − 累計(n−1)，前一季缺就不算），
    資產負債與期末現金為季底值。金額單位仟元、EPS 元。"""
    cum: dict[str, dict] = {}
    bal: dict[str, dict] = {}
    for key, doc in store.load("fsq"):
        y, q = int(key[:4]), int(key[5])
        for m in ("sii", "otc"):
            for c, d in (doc.get(f"is_{m}") or {}).items():
                cum.setdefault(c, {}).setdefault((y, q), {}).update(d)
            for c, d in (doc.get(f"cf_{m}") or {}).items():
                cum.setdefault(c, {}).setdefault((y, q), {}).update({k: v for k, v in d.items() if k != "cash"})
                if d.get("cash") is not None:
                    bal.setdefault(c, {}).setdefault((y, q), {})["cash"] = d["cash"]
            for c, d in (doc.get(f"bs_{m}") or {}).items():
                bal.setdefault(c, {}).setdefault((y, q), {}).update(d)
    out: dict[str, dict] = {}
    for c in set(cum) | set(bal):
        e: dict[str, dict] = {}
        cc = cum.get(c) or {}
        for (y, q), d in cc.items():
            if q == 1:
                one = {k: d[k] for k in FS_FLOW if k in d}
            else:
                p = cc.get((y, q - 1))
                if not p:
                    continue
                one = {k: round(d[k] - p[k], 4) for k in FS_FLOW if k in d and k in p}
            if one:
                e.setdefault(f"{y}-{QEND[q]}", {}).update(one)
        for (y, q), d in (bal.get(c) or {}).items():
            e.setdefault(f"{y}-{QEND[q]}", {}).update(d)
        if e:
            out[c] = e
    return out


def update_isq() -> int:
    """每季法定期限過後補一次綜合損益表彙總（一季兩請求）；平常沒有缺就不發請求。"""
    n = 0
    for y, q in _quarters_due():
        doc = store.read("v3isq", f"{y}Q{q}") or {}
        if doc.get("sii") and doc.get("otc"):
            continue
        if y < 2013:
            continue
        new = dict(doc)
        for m in ("sii", "otc"):
            if not new.get(m):
                d = market.mops_is(m, y, q)
                if d and len(d) >= 200:
                    new[m] = d
        if new != doc:
            store.write("v3isq", f"{y}Q{q}", new)
            n += 1
    return n


# ── 已下市公司名稱（逐筆交易顯示用；docs/lab_trades_plan.md 第 5 節） ─────────────

NAMES_SRC = [  # (說明, 網址)；一個來源一個請求，依序試，抓到的併起來
    ("FinMind 下市櫃表", "https://api.finmindtrade.com/api/v4/data?dataset=TaiwanStockDelisting"),
    ("FinMind 台股總覽", "https://api.finmindtrade.com/api/v4/data?dataset=TaiwanStockInfo"),
    ("證交所終止上市", "https://www.twse.com.tw/rwd/zh/company/suspendListing?response=json"),
    ("櫃買終止上櫃", "https://www.tpex.org.tw/www/zh-tw/company/suspendListing?response=json"),
]


def _name_pairs(doc) -> list[tuple[str, str]]:
    """任意 JSON（FinMind data、證交所 rwd tables、櫃買 tables）→ [(代號, 名稱)]：同一列裡 4 碼數字＋含中文的欄位。"""
    import re
    rows = []
    if isinstance(doc, dict):
        if isinstance(doc.get("data"), list):
            rows += doc["data"]
        for t in doc.get("tables") or []:
            if isinstance(t, dict):
                rows += t.get("data") or []
    out = []
    for r in rows:
        if isinstance(r, dict):
            c, n = str(r.get("stock_id") or "").strip(), str(r.get("stock_name") or "").strip()
            if c and n:
                out.append((c, n))
            continue
        if not isinstance(r, (list, tuple)):
            continue
        cells = [re.sub(r"<[^>]+>", "", str(x)).strip() for x in r]
        c = next((x for x in cells if re.fullmatch(r"\d{4}", x)), None)
        n = next((x for x in cells if re.search(r"[一-鿿]", x) and not re.search(r"\d{2,3}/\d{1,2}/\d{1,2}", x)), None)
        if c and n:
            out.append((c, n))
    return out


def update_names_hist() -> dict:
    """長歷史裡「目前名稱表沒有」的代號（多為已下市）→ data/lab/names_hist.json {代號: 名稱}。
    名稱表＝names_mkt.json（官方價量順手收的）＋names.json（ETF 持股）。抓不到的印出代號，頁面顯示代號。容器內不跑。"""
    import json
    from ..http import get_bytes
    have = {**(store.read_json("names_mkt.json", {}) or {}), **(store.read_json("names.json", {}) or {})}
    old = store.read_json("names_hist.json", {}) or {}
    want = {c for c in store.dates("v3px") if stock(c) and c not in have and c not in old}
    got: dict[str, str] = {}
    for lbl, url in NAMES_SRC:
        if not want - set(got):
            break
        try:
            doc = json.loads(get_bytes(url, retries=1, timeout=40, use_cache=False).decode("utf-8"))
        except Exception as e:                            # noqa: BLE001 —— 記下原因，換下一個來源
            market.log(f"[名稱] {lbl} ✗ {str(e)[:120]}")
            continue
        pairs = _name_pairs(doc)
        hit = {c: n for c, n in pairs if c in want and c not in got}
        st = doc.get("status") if isinstance(doc, dict) else None
        smp = json.dumps((doc.get("data") or [None])[0] if isinstance(doc, dict) and doc.get("data") else
                         (doc if not isinstance(doc, dict) else {k: doc[k] for k in list(doc)[:4]}), ensure_ascii=False)[:200]
        market.log(f"[名稱] {lbl}：status={st} 解析 {len(pairs)} 對、補到 {len(hit)} 檔｜樣本={smp}")
        got.update(hit)
    if got:
        store.write_json("names_hist.json", {**old, **got})
    left = sorted(want - set(got))
    market.log(f"[名稱] 需要 {len(want)} 檔，本輪補到 {len(got)} 檔；仍缺 {len(left)} 檔：{' '.join(left[:40])}")
    return {"want": len(want), "got": len(got), "left": left}
