"""景氣溫度頁的資料抓取（docs/lab_heat_plan.md 第 7 節；來源由 CI 探針確認，結果見規劃文件第 10 節）。

只在 CI 跑（本容器的 proxy 擋這些站）。每個來源各自失敗、各自降級：抓不到就保留既有的檔，不把有值的檔洗成空。
存檔都走 heatdata.save()：data/lab/heat/{名稱}.json.gz，{"src", "d": {日期或 YYYY-MM: 值}}。

  margin    FinMind 融資融券合計（上市）       {日期: [融資金額(元), 融資張數, 融券張數]}           2001 起
  inst      FinMind 三大法人買賣金額合計       {日期: {名稱: 買賣超(元)}}                          2004 起
  futi      FinMind 期貨法人未平倉（TX/MTX/TMF）{日期: {契約: {身份: [多單口數, 空單口數]}}}         2018-06 起
  opti      FinMind 選擇權法人未平倉（TXO）    {日期: {買權/賣權: {身份: [多單金額, 空單金額](千元)}}} 2018-06 起
  mtxoi     FinMind 小台日行情                 {日期: 一般時段全部月份未平倉合計}                    2005 起
  pcr       期交所 P/C 比                       {日期: [賣權量, 買權量, 量比%, 賣權未平倉, 買權未平倉, 未平倉比%]}
  vixtw     期交所 台指 VIX 月檔                {日期: 收盤}（免費只保留近幾個月，從現在開始累積）
  taiex     Yahoo ^TWII                        {日期: 收盤}                                         1997-07 起
  vix       Yahoo ^VIX                         {日期: 收盤}
  turnover  證交所 FMTQIK                      {日期: [成交金額(元), 加權指數]}                      2000 起（每月一請求）
  usdtwd    央行 新台幣每日收盤                 {日期: 匯率}                                         2008 起
  ndc       國發會 景氣指標與燈號（最新修正值）  {YYYY-MM: [領先, 領先不含趨勢, 同時, 同時不含趨勢, 落後, 落後不含趨勢, 分數, 燈號]}
  ndc_first 國發會 景氣分數「第一次看到」的值    {YYYY-MM: [分數, 看到的日期]}（從開始抓那天起累積，日後可驗證修正幅度）
  pmi       國發會 製造業 PMI                   {YYYY-MM: PMI}                                       2012-07 起
  orders    經濟部 外銷訂單金額（百萬美元）       {YYYY-MM: 金額}                                      1984 起
  money     央行 貨幣總計數（日平均）            {YYYY-MM: [M1B, M1B 年增率, M2, M2 年增率]}            1987-05 起
  twcpi     主計總處 消費者物價總指數            {YYYY-MM: [指數, 年增率]}                               1981 起
  hyg、ief  Yahoo 含息還原收盤                   {日期: 還原收盤}（新配息會改寫整段歷史，每次整段換掉）    2007-04／2002 起
  effr      有效聯邦基金利率                     {日期: 利率}：2016-02 以前 DBnomics 轉載聯準會 H.15，之後紐約聯準銀行  1954 起
  fedtgt    聯邦基金利率目標區間                 {日期: [下限, 上限]}（紐約聯準銀行）                     2016-03 起
  uscpi     勞工統計局 CPI-U（未季調）           {YYYY-MM: 指數}                                       1985 起
  ust       美國財政部 每日公債殖利率            {日期: [3 個月, 2 年, 10 年]}                           1990 起
  breadth   自算廣度（heatdata.breadth）          {日期: [上漲, 下跌, 站上 60 日線, 有 60 日線, 創新高, 創新低, 有 250 日]}  2013 起
  large     期交所 大額交易人未沖銷部位（期貨）   {日期: {商品: {交易人類別: [前五大買, 前五大賣, 前十大買, 前十大賣, 全市場未沖銷]}}}
            只留全部月份（999999）；商品 TX 臺股期貨、MTX 小型臺指；類別 "0"＝全部交易人、"1"＝特定法人   2004-07 起
  sbl       證交所 TWT93U 信用額度總量管制餘額表 {日期: [融券今日餘額合計(股), 借券賣出當日餘額合計(股), 檔數]}
            回補每週一天（qfii_days）、之後每天                                                         2005-07 起
  daytrade  證交所 TWTB4U 當日沖銷交易統計      {日期: [當沖成交股數占市場%, 當沖買進金額占市場%, 當沖賣出金額占市場%, 當沖買進金額(元)]}
            回補每週一天、之後每天                                                                       2014-01 起
（large、sbl、daytrade：docs/lab_dims_plan.md 面向指標盤查第 1 段新加）
"""
from __future__ import annotations

import io
import json
import re
import ssl
import time
import urllib.parse
import urllib.request
import zipfile
from datetime import date, timedelta
from pathlib import Path

from ..clock import today_tw
from ..http import _CTX, get_bytes
from . import heatdata as HD
from .market import log, post_bytes

ROOT = Path(__file__).resolve().parents[2]

BROWSER = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                         "(KHTML, like Gecko) Chrome/124.0 Safari/537.36"}
FM = "https://api.finmindtrade.com/api/v4/data?dataset={ds}{did}&start_date={a}&end_date={z}"


def _get(url: str, *, timeout: int = 60, headers: dict | None = None) -> bytes:
    return get_bytes(url, retries=2, timeout=timeout, use_cache=False, headers=headers or BROWSER)


def _merge(name: str, src: str, new: dict) -> int:
    """新值覆蓋同日舊值；值為 None 不寫；本次什麼都沒抓到就不動檔。回傳新增或改動的筆數。"""
    new = {k: v for k, v in new.items() if v is not None}
    if not new:
        return 0
    old = HD.load(name)
    n = sum(1 for k, v in new.items() if old.get(k) != v)
    if n:
        HD.save(name, src, {**old, **new})
    return n


HOLE_N = 250          # 一年：太短的話補好的那一天過幾週又會不見


def fill_holes(old: dict, new: dict) -> dict:
    """new 最近 HOLE_N 筆裡，原有的有、這次沒有的那幾天 → 原有的值 ×（前一天 新÷舊）補進 new（含息還原會改寫歷史，不能直接搬）。"""
    if len(new) < 2:
        return new
    lo, hi = sorted(new)[-HOLE_N:][0], max(new)
    out = dict(new)
    for d in sorted(k for k in old if lo < k < hi and k not in new):
        p = max(k for k in out if k < d)
        if old.get(p) and isinstance(out[p], (int, float)) and isinstance(old[d], (int, float)):
            out[d] = round(old[d] * out[p] / old[p], 6)
    return dict(sorted(out.items()))


def _replace(name: str, src: str, new: dict) -> int:
    """整段換掉（給會改寫歷史的資料，例如含息還原收盤）；這次拿到的筆數少於原有 9 成就只補不換，免得半份回應洗掉歷史；
    最後一天比原有的還早＝來源這次少給（Yahoo 偶爾少一根，2026-12-23 HYG、IEF 從 12/22 退回 12/21），整份不換；
    src＝yahoo 的近 HOLE_N 筆中間少一天、原有的卻有（那一根收盤是空值）→ 照前一天的比例換算補回去，不留洞。"""
    new = {k: v for k, v in new.items() if v is not None}
    if not new:
        return 0
    old = HD.load(name)
    if len(new) < 0.9 * len(old):
        log(f"[heat] {name} 這次只拿到 {len(new)} 筆（原有 {len(old)} 筆），只補不換")
        return _merge(name, src, new)
    if old and max(new) < max(old):
        log(f"[heat] {name} 這次只到 {max(new)}（原有到 {max(old)}），不換")
        return 0
    if src == "yahoo":
        new = fill_holes(old, new)
    n = sum(1 for k, v in new.items() if old.get(k) != v) + sum(1 for k in old if k not in new)
    if n:
        HD.save(name, src, new)
    return n


def _post_json(url: str, body: dict, timeout: int = 60) -> dict:
    req = urllib.request.Request(url, data=json.dumps(body).encode(), headers={
        **BROWSER, "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout, context=_CTX) as r:
        return json.loads(r.read().decode("utf-8"))


def _finmind(ds: str, did: str, a: str, z: str | None = None) -> list[dict]:
    url = FM.format(ds=ds, did=f"&data_id={did}" if did else "", a=a, z=z or today_tw().isoformat())
    doc = json.loads(_get(url, timeout=120).decode("utf-8"))
    if str(doc.get("status")) != "200":
        raise RuntimeError(f"FinMind {ds} {did} status={doc.get('status')} {str(doc.get('msg'))[:80]}")
    return doc.get("data") or []


# ── FinMind ──────────────────────────────────────────────────────────

def fm_margin(a: str) -> int:
    out: dict = {}
    for r in _finmind("TaiwanStockTotalMarginPurchaseShortSale", "", a):
        d, nm, v = str(r.get("date"))[:10], r.get("name"), r.get("TodayBalance")
        if v is None:
            continue
        k = {"MarginPurchaseMoney": 0, "MarginPurchase": 1, "ShortSale": 2}.get(nm)
        if k is not None:
            out.setdefault(d, [None, None, None])[k] = v
    return _merge("margin", "finmind", {d: v for d, v in out.items() if v[0] is not None})


def fm_inst(a: str) -> int:
    out: dict = {}
    for r in _finmind("TaiwanStockTotalInstitutionalInvestors", "", a):
        d, nm = str(r.get("date"))[:10], r.get("name")
        if nm and r.get("buy") is not None and r.get("sell") is not None:
            out.setdefault(d, {})[nm] = r["buy"] - r["sell"]
    return _merge("inst", "finmind", out)


def fm_futi(a: str) -> int:
    out: dict = {}
    for fid in ("TX", "MTX", "TMF"):
        for r in _finmind("TaiwanFuturesInstitutionalInvestors", fid, a):
            d, who = str(r.get("date"))[:10], r.get("institutional_investors")
            lo, sh = r.get("long_open_interest_balance_volume"), r.get("short_open_interest_balance_volume")
            if who and lo is not None and sh is not None:
                out.setdefault(d, {}).setdefault(fid, {})[who] = [lo, sh]
        time.sleep(1)
    return _merge("futi", "finmind", out)


def fm_opti(a: str) -> int:
    out: dict = {}
    for r in _finmind("TaiwanOptionInstitutionalInvestors", "TXO", a):
        d, cp, who = str(r.get("date"))[:10], r.get("call_put"), r.get("institutional_investors")
        lo, sh = r.get("long_open_interest_balance_amount"), r.get("short_open_interest_balance_amount")
        if cp and who and lo is not None and sh is not None:
            out.setdefault(d, {}).setdefault(cp, {})[who] = [lo, sh]
    return _merge("opti", "finmind", out)


def fm_mtxoi(a: str) -> int:
    """小台全市場未平倉：一般時段（position）、單一月份（不含價差 a/b）的未平倉合計。"""
    out: dict = {}
    for r in _finmind("TaiwanFuturesDaily", "MTX", a):
        if r.get("trading_session") != "position" or "/" in str(r.get("contract_date")):
            continue
        d, oi = str(r.get("date"))[:10], r.get("open_interest")
        if oi:
            out[d] = out.get(d, 0) + int(oi)
    return _merge("mtxoi", "finmind", out)


# ── 期交所 ───────────────────────────────────────────────────────────

def _months(a: date, z: date):
    y, m = a.year, a.month
    while (y, m) <= (z.year, z.month):
        yield y, m
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)


def _have_months(name: str) -> dict[str, int]:
    have: dict[str, int] = {}
    for k in HD.load(name):
        have[k[:7]] = have.get(k[:7], 0) + 1
    return have


def _skip_month(have: dict, y: int, m: int, z: date) -> bool:
    """整月已有（≥ 15 個交易日）就跳過；本月與上月每次重抓（月中還在增加、月初可能補登）。"""
    cur = (z.year, z.month)
    prev = (z.year - (z.month == 1), (z.month - 2) % 12 + 1)
    return (y, m) not in (cur, prev) and have.get(f"{y:04d}-{m:02d}", 0) >= 15


def taifex_pcr(a: date, z: date | None = None, budget_s: float = 600) -> int:
    z = z or today_tw()
    out: dict = {}
    t0 = time.time()
    have = _have_months("pcr")
    for y, m in _months(a, z):
        if time.time() - t0 > budget_s:
            log("[heat] P/C 回補時間到，下一輪續補")
            break
        if _skip_month(have, y, m, z):
            continue
        s = date(y, m, 1)
        e = (date(y + (m == 12), m % 12 + 1, 1) - timedelta(days=1))
        try:
            txt = post_bytes("https://www.taifex.com.tw/cht/3/pcRatioDown",
                             {"queryStartDate": f"{s:%Y/%m/%d}", "queryEndDate": f"{min(e, z):%Y/%m/%d}"},
                             timeout=60, retries=2).decode("cp950", "replace")
        except Exception as ex:                           # noqa: BLE001
            log(f"[heat] P/C {y}-{m:02d} ✗ {str(ex)[:80]}")
            continue
        for ln in txt.splitlines():
            c = [x.strip() for x in ln.split(",")]
            mm = re.match(r"^(\d{4})/(\d{1,2})/(\d{1,2})$", c[0]) if c else None
            if not mm or len(c) < 7:
                continue
            try:
                vals = [float(x.replace("%", "")) for x in c[1:7]]
            except ValueError:
                continue
            out[f"{int(mm.group(1)):04d}-{int(mm.group(2)):02d}-{int(mm.group(3)):02d}"] = vals
        time.sleep(0.5)
    return _merge("pcr", "taifex", out)


def taifex_vix(months: int = 4) -> int:
    """台指 VIX 月檔（只保留近幾個月；更早的回 404 頁）。欄位：日期、時間、指數、收盤前 1 分鐘平均。"""
    out: dict = {}
    t = today_tw()
    for k in range(months):
        y, m = t.year, t.month - k
        while m <= 0:
            y, m = y - 1, m + 12
        url = f"https://www.taifex.com.tw/file/taifex/Dailydownload/vix/log2data/{y}{m:02d}new.txt"
        try:
            txt = _get(url, timeout=40).decode("cp950", "replace")
        except Exception as ex:                           # noqa: BLE001
            log(f"[heat] 台指 VIX {y}{m:02d} ✗ {str(ex)[:80]}")
            continue
        if "<html" in txt[:300].lower():
            continue
        for ln in txt.splitlines():
            c = [x for x in ln.split("\t") if x.strip()]
            if len(c) >= 3 and re.match(r"^\d{8}$", c[0]):
                try:
                    v = float(c[2])
                except ValueError:
                    continue
                out[f"{c[0][:4]}-{c[0][4:6]}-{c[0][6:]}"] = v
    return _merge("vixtw", "taifex", out)


# ── Yahoo ────────────────────────────────────────────────────────────

def yahoo(name: str, sym: str, start: str) -> int:
    from .market import yahoo_hist_from
    h = yahoo_hist_from(sym, start)
    return _merge(name, "yahoo", {d: row[3] for d, row in h.items() if row and row[3]})


def yahoo_adj(name: str, sym: str, start: str) -> int:
    """含息還原收盤（adjclose；沒有就用收盤）。新的配息會把整段歷史重算一次，所以每次抓整段、整段換掉。"""
    from .market import yahoo_hist_from
    h = yahoo_hist_from(sym, start, adj=True)
    return _replace(name, "yahoo", {d: (row[5] if len(row) > 5 and row[5] else row[3])
                                    for d, row in h.items() if row and row[3]})


# ── 證交所 ───────────────────────────────────────────────────────────

def twse_turnover(a: date, z: date | None = None, budget_s: float = 1500) -> int:
    """FMTQIK：每月一請求，每日成交金額與加權指數（民國日期）。"""
    z = z or today_tw()
    out: dict = {}
    t0 = time.time()
    have = _have_months("turnover")
    for y, m in _months(a, z):
        if time.time() - t0 > budget_s:
            log("[heat] 成交金額回補時間到，下一輪續補")
            break
        if _skip_month(have, y, m, z):
            continue
        url = f"https://www.twse.com.tw/rwd/zh/afterTrading/FMTQIK?date={y}{m:02d}01&response=json"
        try:
            doc = json.loads(_get(url, timeout=40).decode("utf-8"))
        except Exception as ex:                           # noqa: BLE001
            log(f"[heat] FMTQIK {y}-{m:02d} ✗ {str(ex)[:80]}")
            time.sleep(3.5)
            continue
        for r in doc.get("data") or []:
            mm = re.match(r"^\s*(\d{2,3})/(\d{2})/(\d{2})", str(r[0]))
            if not mm:
                continue
            d = f"{int(mm.group(1)) + 1911:04d}-{mm.group(2)}-{mm.group(3)}"
            try:
                out[d] = [float(str(r[2]).replace(",", "")), float(str(r[4]).replace(",", ""))]
            except (ValueError, IndexError):
                continue
        time.sleep(3.5)
    return _merge("turnover", "twse", out)


# ── 央行 ─────────────────────────────────────────────────────────────

def cbc_usdtwd() -> int:
    rows = json.loads(_get("https://cpx.cbc.gov.tw/api/OpenData/FTDOpenData_Day").decode("utf-8"))
    out = {}
    for r in rows or []:
        d, v = str(r.get("日期") or ""), r.get("NTD_USD")
        if re.match(r"^\d{8}$", d) and v not in (None, "", "-"):
            out[f"{d[:4]}-{d[4:6]}-{d[6:]}"] = float(v)
    return _merge("usdtwd", "cbc", out)


# ── 國發會、經濟部 ────────────────────────────────────────────────────

NDC_ZIP = ("https://ws.ndc.gov.tw/Download.ashx?u=LzAwMS9hZG1pbmlzdHJhdG9yLzEwL3JlbGZpbGUvNTc4MS82MzkyL2VhMjM1YmQ5LWQwNTItNGE2OS1hYmZjLWQ1Yzc4NWQzZDBlMi56aXA%3d"
           "&n=5pmv5rCj5oyH5qiZ5Y%2bK54eI6JmfLnppcA%3d%3d&icon=.zip")
NDC_PMI = ("https://ws.ndc.gov.tw/Download.ashx?u=LzAwMS9hZG1pbmlzdHJhdG9yLzEwL3JlbGZpbGUvNTc4MS82MzkxL2JmOGE0ZWI3LTEwZmUtNGZhMC1iNjQ2LTMwZTg5MGQwMjE4YS5jc3Y%3d"
           "&n=6Ie654Gj5o6h6LO857aT55CG5Lq65oyH5pW4KHBtaeWPim5taSkuY3N2&icon=.csv")


def _num(x):
    try:
        return float(str(x).replace(",", "").strip())
    except ValueError:
        return None


def parse_ndc_exports(txt: str) -> dict:
    """國發會「同時指標構成項目.csv」表頭含「海關出口值」那一欄（十億元）→ {年-月: 值}（第三版 B5）。"""
    return parse_ndc_col(txt, "海關出口值", "同時指標構成項目.csv")


def parse_ndc_col(txt: str, needle: str, fname: str = "") -> dict:
    """國發會構成項目 CSV：表頭含 needle 的那一欄 → {年-月: 值}。"""
    rows = txt.splitlines()
    head = [x.strip().strip('"') for x in (rows[0] if rows else "").split(",")]
    j = next((i for i, h in enumerate(head) if needle in h), None)
    if j is None:
        raise ValueError(f"{fname} 找不到{needle}欄：{head}")
    out = {}
    for ln in rows[1:]:
        c = [x.strip().strip('"') for x in ln.split(",")]
        if len(c) > j and re.match(r"^\d{6}$", c[0]) and _num(c[j]) is not None and c[j] != "":
            out[f"{c[0][:4]}-{c[0][4:]}"] = _num(c[j])
    return out


def ndc() -> int:
    zf = zipfile.ZipFile(io.BytesIO(_get(NDC_ZIP, timeout=90)))
    try:                                                        # 出口另存；失敗不影響景氣燈號
        ex = parse_ndc_exports(zf.read("同時指標構成項目.csv").decode("utf-8-sig"))
        print(f"[heat] 出口（國發會同時指標構成項目）：{_merge('exports', 'ndc', ex)} 筆新增或改動，共 {len(ex)} 個月", flush=True)
    except Exception as e:                                      # noqa: BLE001
        print(f"[heat] 出口 ✗ {type(e).__name__}: {str(e)[:200]}", flush=True)
    try:                                                        # 股價指數（月平均）：第六版延伸樣本、只當穩健度（第 15.3 節）
        lf = next(n for n in zf.namelist() if n == "領先指標構成項目.csv")    # 另有 schema-領先指標構成項目.csv（欄位說明）
        lt = zf.read(lf).decode("utf-8-sig")
        print(f"[heat] 領先指標構成項目表頭：{lt.splitlines()[0][:300]}", flush=True)
        st = parse_ndc_col(lt, "股價指數", lf)
        print(f"[heat] 股價指數（國發會領先指標構成項目，月平均）：{_merge('taiexm', 'ndc', st)} 筆新增或改動，"
              f"共 {len(st)} 個月（{min(st) if st else '—'}～{max(st) if st else '—'}）", flush=True)
    except Exception as e:                                      # noqa: BLE001
        print(f"[heat] 股價指數 ✗ {type(e).__name__}: {str(e)[:200]}；壓縮檔：{zf.namelist()}", flush=True)
    fn = next(n for n in zf.namelist() if n == "景氣指標與燈號.csv")
    txt = zf.read(fn).decode("utf-8-sig")
    out: dict = {}
    for ln in txt.splitlines()[1:]:
        c = [x.strip().strip('"') for x in ln.split(",")]
        if len(c) < 9 or not re.match(r"^\d{6}$", c[0]):
            continue
        ym = f"{c[0][:4]}-{c[0][4:]}"
        out[ym] = [_num(x) for x in c[1:8]] + [c[8] if c[8] not in ("-", "") else None]
    n = _merge("ndc", "ndc", out)
    first = HD.load("ndc_first")
    if not first:      # 第一次抓：現有月份都已是修正後的值，記成「回補」、不當作第一次公布的值
        _merge("ndc_first", "ndc", {ym: [None, "回補"] for ym in out})
    else:
        today = today_tw().isoformat()
        _merge("ndc_first", "ndc", {ym: [v[6], today] for ym, v in out.items() if v[6] is not None and ym not in first})
    return n


def ndc_pmi() -> int:
    txt = _get(NDC_PMI, timeout=60).decode("utf-8-sig", "replace")
    out = {}
    for ln in txt.splitlines()[1:]:
        c = [x.strip() for x in ln.split(",")]
        if len(c) >= 2 and re.match(r"^\d{6}$", c[0]) and _num(c[1]) is not None:
            out[f"{c[0][:4]}-{c[0][4:]}"] = _num(c[1])
    return _merge("pmi", "ndc", out)


def moea_orders() -> int:
    url = "https://service.moea.gov.tw/EE520/opendata/" + urllib.parse.quote("經濟部統計處_外銷訂單_按地區分.csv")
    txt = _get(url, timeout=90).decode("utf-8-sig", "replace")
    out = {}
    for ln in txt.splitlines()[1:]:
        c = [x.strip() for x in ln.split(",")]
        if len(c) < 5 or c[1] != "00" or not re.match(r"^\d{5}$", c[3]):
            continue
        y, m = int(c[3][:3]) + 1911, int(c[3][3:])
        v = _num(c[4])
        if v is not None:
            out[f"{y:04d}-{m:02d}"] = v
    return _merge("orders", "moea", out)


def cbc_money() -> int:
    """央行 EF15M01（貨幣總計數，日平均）：每個月一列，每項兩欄（原始值、年增率）；M1B、M2 依欄名找位置。"""
    doc = json.loads(_get("https://cpx.cbc.gov.tw/API/DataAPI/Get?FileName=EF15M01", timeout=90).decode("utf-8"))
    data = doc.get("data") or {}
    names = [str((x or {}).get("data") or "").replace(" ", "") for x in ((data.get("structure") or {}).get("Table1") or [])]
    i1 = next(i for i, n in enumerate(names) if n.endswith("Ｍ１Ｂ"))
    i2 = next(i for i, n in enumerate(names) if n.endswith("Ｍ２"))
    out = {}
    for row in data.get("dataSets") or []:
        mm = re.match(r"^(\d{4})M(\d{2})$", str(row[0]))
        if not mm:
            continue

        def at(j):
            return _num(row[j]) if j < len(row) else None
        out[f"{mm.group(1)}-{mm.group(2)}"] = [at(1 + 2 * i1), at(2 + 2 * i1), at(1 + 2 * i2), at(2 + 2 * i2)]
    return _merge("money", "cbc", {k: v for k, v in out.items() if v[0] is not None and v[2] is not None})


# ── 主計總處（伺服器沒送中繼憑證：信任清單加 TWCA 中繼憑證，照常完整驗證） ───────────────

DGBAS_CPI = "https://ws.dgbas.gov.tw/001/Upload/461/relfile/11525/230555/pr0101a1m.xml"
TWCA_PEM = ROOT / "config" / "certs" / "twca_ssl_ca.pem"


def _twca_ctx() -> ssl.SSLContext:
    import certifi
    ctx = ssl.create_default_context(cafile=certifi.where())
    ctx.load_verify_locations(cafile=str(TWCA_PEM))
    return ctx


def parse_dgbas_cpi(txt: str) -> dict:
    """XML 的每個 <Obs>：Item（總指數…）、TIME_PERIOD（1981M01）、TYPE（原始值／年增率(%)）、Item_VALUE。"""
    out: dict = {}
    for blk in re.findall(r"<Obs>(.*?)</Obs>", txt, re.S):
        it = re.search(r"<Item>(.*?)</Item>", blk)
        if not it or not re.match(r"^總指數(\(|（|$)", it.group(1)) or "不含" in it.group(1):
            continue
        tp = re.search(r"<TIME_PERIOD>(\d{4})M(\d{2})</TIME_PERIOD>", blk)
        ty = re.search(r"<TYPE>(.*?)</TYPE>", blk)
        v = re.search(r"<Item_VALUE>(.*?)</Item_VALUE>", blk)
        if not (tp and ty and v):
            continue
        k = 0 if ty.group(1).startswith("原始值") else 1 if ty.group(1).startswith("年增率") else None
        x = _num(v.group(1))
        if k is not None and x is not None:
            out.setdefault(f"{tp.group(1)}-{tp.group(2)}", [None, None])[k] = x
    return out


def dgbas_cpi() -> int:
    req = urllib.request.Request(DGBAS_CPI, headers=BROWSER)
    with urllib.request.urlopen(req, timeout=180, context=_twca_ctx()) as r:
        txt = r.read().decode("utf-8", "replace")
    return _merge("twcpi", "dgbas", parse_dgbas_cpi(txt))


# ── 美國：利率、物價、殖利率 ─────────────────────────────────────────

NYFED = "https://markets.newyorkfed.org/api/rates/unsecured/effr/search.json?startDate={a}&endDate={z}"
DBN = "https://api.db.nomics.world/v22/series/{p}?observations=1&format=json"
BLS = "https://api.bls.gov/publicAPI/v1/timeseries/data/"
UST = ("https://home.treasury.gov/resource-center/data-chart-center/interest-rates/daily-treasury-rates.csv/{y}/all"
       "?type=daily_treasury_yield_curve&field_tdr_date_value={y}&page&_format=csv")
EFFR_SRC = "fed_h15+nyfed"
NYFED_START = "2016-03-01"


def nyfed_effr(a: str = NYFED_START) -> int:
    doc = json.loads(_get(NYFED.format(a=a, z=today_tw().isoformat()), timeout=90).decode("utf-8"))
    eff, tgt = {}, {}
    for r in doc.get("refRates") or []:
        d = str(r.get("effectiveDate") or "")[:10]
        if not re.match(r"^\d{4}-\d{2}-\d{2}$", d):
            continue
        if r.get("percentRate") is not None:
            eff[d] = float(r["percentRate"])
        if r.get("targetRateFrom") is not None and r.get("targetRateTo") is not None:
            tgt[d] = [float(r["targetRateFrom"]), float(r["targetRateTo"])]
    _merge("fedtgt", "nyfed", tgt)
    return _merge("effr", EFFR_SRC, eff)


def parse_dbnomics(doc: dict) -> dict:
    docs = ((doc.get("series") or {}).get("docs")) or []
    if not docs:
        raise RuntimeError("DBnomics 沒有資料")
    s = docs[0]
    return {str(p): float(v) for p, v in zip(s.get("period") or [], s.get("value") or [])
            if isinstance(v, (int, float)) and not isinstance(v, bool)}


def dbn_effr(before: str = NYFED_START) -> int:
    """聯準會 H.15 有效聯邦基金利率（DBnomics 轉載，1954 起）：只取紐約聯準銀行沒有的 2016-03 以前。"""
    d = parse_dbnomics(json.loads(_get(DBN.format(p="FED/H15/RIFSPFF_N.B"), timeout=120).decode("utf-8")))
    return _merge("effr", EFFR_SRC, {k: v for k, v in d.items() if re.match(r"^\d{4}-\d{2}-\d{2}$", k) and k < before})


def bls_cpi(y0: int, y1: int | None = None) -> int:
    """勞工統計局 API v1（不用金鑰）：POST 一次最多 10 年；GET 不吃年份參數。"""
    y1 = y1 or today_tw().year
    out: dict = {}
    a = y0
    while a <= y1:
        z = min(a + 9, y1)
        doc = _post_json(BLS, {"seriesid": ["CUUR0000SA0"], "startyear": str(a), "endyear": str(z)})
        if doc.get("status") != "REQUEST_SUCCEEDED":
            raise RuntimeError(f"BLS {a}–{z} {doc.get('status')} {str(doc.get('message'))[:120]}")
        for r in ((((doc.get("Results") or {}).get("series") or [{}])[0]) or {}).get("data") or []:
            p, v = str(r.get("period") or ""), _num(r.get("value"))
            if re.match(r"^M(0[1-9]|1[0-2])$", p) and v is not None:
                out[f"{r.get('year')}-{p[1:]}"] = v
        a = z + 1
        time.sleep(1)
    return _merge("uscpi", "bls", out)


def parse_treasury(txt: str) -> dict:
    lines = [ln for ln in txt.lstrip("\ufeff").splitlines() if ln.strip()]
    if not lines:
        return {}
    hdr = [h.strip().strip('"') for h in lines[0].split(",")]
    cols = [hdr.index(k) if k in hdr else None for k in ("3 Mo", "2 Yr", "10 Yr")]
    out = {}
    for ln in lines[1:]:
        c = ln.split(",")
        mm = re.match(r"^(\d{2})/(\d{2})/(\d{4})$", c[0].strip())
        if not mm:
            continue
        row = [_num(c[j]) if j is not None and j < len(c) and c[j].strip() else None for j in cols]
        if any(v is not None for v in row):
            out[f"{mm.group(3)}-{mm.group(1)}-{mm.group(2)}"] = row
    return out


def treasury(y0: int, y1: int | None = None) -> int:
    y1 = y1 or today_tw().year
    out: dict = {}
    for y in range(y0, y1 + 1):
        try:
            out.update(parse_treasury(_get(UST.format(y=y), timeout=60).decode("utf-8", "replace")))
        except Exception as ex:                           # noqa: BLE001
            log(f"[heat] 美國公債殖利率 {y} ✗ {str(ex)[:80]}")
        time.sleep(0.5)
    return _merge("ust", "treasury", out)


# ── 第三階段（規劃文件第 13 節）：場邊資金、外資持股、銀行資金、投信持股比重 ─────────────

OFR_MMF = "https://data.financialresearch.gov/v1/series/timeseries?mnemonic=MMF-MMF_TOT-M"
QFIIS = "https://www.twse.com.tw/rwd/zh/fund/MI_QFIIS_cat?date={d}&response=json"
CBC_API = "https://cpx.cbc.gov.tw/API/DataAPI/Get?FileName={f}"
SITCA_W = "https://www.sitca.org.tw/ROC/Industry/IN2616.aspx?pid=IN22605_02"
SITCA_START = "2021-10"                                         # 週持股比重表最早的月份


def ofr_mmf() -> int:
    """OFR 美國貨幣市場基金總資產（月底，美元）：[[YYYY-MM-DD, 值], ...] → {YYYY-MM: 值}。"""
    rows = json.loads(_get(OFR_MMF, timeout=90).decode("utf-8"))
    out = {}
    for r in rows or []:
        if isinstance(r, list) and len(r) >= 2 and re.match(r"^\d{4}-\d{2}-\d{2}$", str(r[0])) and r[1] is not None:
            out[str(r[0])[:7]] = float(r[1])
    return _merge("mmf", "ofr", out)


def parse_qfiis(doc: dict) -> list | None:
    """證交所類股持股比率表 → [外資及陸資持有股數合計, 總發行股數合計]（所有類股加總；有「合計」列就只用它）。"""
    if str(doc.get("stat")) != "OK":
        return None
    f = [str(x) for x in doc.get("fields") or []]
    ia = next((i for i, x in enumerate(f) if "發行股數" in x), None)
    ib = next((i for i, x in enumerate(f) if "持有" in x and "股數" in x), None)
    if ia is None or ib is None:
        return None
    rows = doc.get("data") or []
    use = [r for r in rows if str(r[0]).strip() in ("合計", "總計")][:1] or rows
    a = b = 0.0
    for r in use:
        x, y = (_num(r[ib]), _num(r[ia])) if len(r) > max(ia, ib) else (None, None)
        if x is not None and y is not None:
            a, b = a + x, b + y
    return [a, b] if b else None


def twse_qfiis(days: list[str], budget_s: float = 1500) -> int:
    """逐日一請求（間隔 3.5 秒）；時間到就停、下一輪續補。days＝要抓的交易日（YYYY-MM-DD）。"""
    out, t0 = {}, time.time()
    for d in days:
        if time.time() - t0 > budget_s:
            log(f"[heat] 外資持股 時間到，抓了 {len(out)} 天，下一輪續補")
            break
        try:
            v = parse_qfiis(json.loads(_get(QFIIS.format(d=d.replace("-", "")), timeout=40).decode("utf-8")))
            if v:
                out[d] = v
        except Exception as ex:                                 # noqa: BLE001
            log(f"[heat] 外資持股 {d} ✗ {str(ex)[:80]}")
        time.sleep(3.5)
    return _merge("qfii", "twse", out)


def qfii_days(cal: list[str], have: dict, start: str = "2004-01-01", recent: int = 15) -> list[str]:
    """回補：每週最後一個交易日（2004 起）；最近 recent 個交易日每天都要。已有的跳過。"""
    out = []
    for i, d in enumerate(cal):
        if d < start or d in have:
            continue
        week_end = i == len(cal) - 1 or date.fromisoformat(cal[i + 1]).isocalendar()[:2] != \
            date.fromisoformat(d).isocalendar()[:2]
        if week_end or i >= len(cal) - recent:
            out.append(d)
    return out


def _cbc_table(code: str) -> tuple[list[str], int, list]:
    doc = json.loads(_get(CBC_API.format(f=code), timeout=90).decode("utf-8"))
    data = doc.get("data") or {}
    st = data.get("structure") or {}
    names = [str((x or {}).get("data") or "").replace(" ", "") for x in (st.get("Table1") or [])]
    return names, max(1, len(st.get("Table2") or [])), data.get("dataSets") or []


CBC_BANK = (("EF25M01", "央行發行單券-定期存單", 0),         # 百萬元（月底）
            ("EF03M01", "貨幣機構存款-合計", 1),               # 年增率（%）
            ("EF35M01", "放款-計", 1),                         # 年增率（%）：全體貨幣機構
            ("EG37M01", "隔夜-加權平均", 0))                   # 月平均（%）


def parse_cbc(names: list[str], width: int, rows: list, name: str, sub: int) -> dict:
    """央行 DataAPI 表 → {YYYY-MM: 值}：欄名完全相同優先、再找結尾相同；每項 width 欄（原始值、年增率…），取第 sub 欄。"""
    i = next((k for k, n in enumerate(names) if n == name), None)
    if i is None:
        i = next(k for k, n in enumerate(names) if n.endswith(name))
    c = 1 + i * width + sub
    out = {}
    for r in rows:
        mm = re.match(r"^(\d{4})M(\d{2})$", str(r[0]))
        if mm and c < len(r) and _num(r[c]) is not None:
            out[f"{mm.group(1)}-{mm.group(2)}"] = _num(r[c])
    return out


def cbc_bank() -> int:
    """→ cbcbank {YYYY-MM: [定存單餘額, 存款年增率, 放款年增率, 隔夜拆款利率]}。各表各自失敗：抓不到的那一欄保留舊值。"""
    old = HD.load("cbcbank")
    out = {k: list(v) for k, v in old.items()}
    got = 0
    for j, (code, name, sub) in enumerate(CBC_BANK):
        try:
            for ym, v in parse_cbc(*_cbc_table(code), name, sub).items():
                out.setdefault(ym, [None] * len(CBC_BANK))[j] = v
            got += 1
        except Exception as ex:                                 # noqa: BLE001
            log(f"[heat] 央行 {code} ✗ {type(ex).__name__}: {str(ex)[:100]}")
        time.sleep(0.5)
    return _merge("cbcbank", "cbc", out) if got else 0


def _attrs(tag: str) -> dict:
    return {k.lower(): v for k, v in re.findall(r'([\w:$.-]+)\s*=\s*"([^"]*)"', tag)}


def _plain(h: str) -> str:
    import html as _h
    return re.sub(r"\s+", " ", _h.unescape(re.sub(r"<[^>]+>", " ", h))).strip()


def parse_sitca_week(h: str) -> dict:
    """投信公會「國內股票型基金持股比重(週)」：表頭「第1週 2026/10/3 …」＋「合計」列 → {週日期: 持股比重%}（0 或 - 是還沒公布）。"""
    dates, out = None, {}
    for r in re.findall(r"<tr\b.*?</tr>", h, re.S | re.I):
        cells = [_plain(c) for c in re.findall(r"<t[dh]\b[^>]*>(.*?)</t[dh]>", r, re.S | re.I)]
        ds = re.findall(r"(\d{4})/(\d{1,2})/(\d{1,2})", " ".join(cells))
        if ds and "週" in " ".join(cells):
            dates = [f"{int(y):04d}-{int(m):02d}-{int(d):02d}" for y, m, d in ds]
        elif dates and cells and cells[0] in ("合計", "總計"):
            for d, v in zip(dates, (_num(c) for c in cells[1:])):
                if v:
                    out[d] = v
    return out


def _sitca_form(h: str, ym: str) -> dict:
    inputs = [_attrs(m) for m in re.findall(r"<input\b[^>]*>", h, re.I)]
    form = {i["name"]: i.get("value", "") for i in inputs if i.get("name") and (i.get("type") or "").lower() == "hidden"}
    for sa, _ in re.findall(r"<select\b([^>]*)>(.*?)</select>", h, re.S | re.I):
        nm = _attrs(sa).get("name") or ""
        if nm:
            form[nm] = ym if nm.endswith("ddlQ_YM") else ""                # 所有國內股票型、所有公司
    btn = next((i for i in inputs if (i.get("type") or "").lower() == "submit" and i.get("name")), None)
    if btn:
        form[btn["name"]] = btn.get("value", "")
    return form


def sitca_week(yms: list[str]) -> int:
    """每個月份一次 GET（拿 ViewState）＋一次 POST；yms＝YYYY-MM。"""
    ctx = _twca_ctx()
    out = {}
    for ym in yms:
        try:
            with urllib.request.urlopen(urllib.request.Request(SITCA_W, headers=BROWSER), timeout=60, context=ctx) as r:
                h = r.read().decode("utf-8", "replace")
            data = urllib.parse.urlencode(_sitca_form(h, ym.replace("-", ""))).encode()
            req = urllib.request.Request(SITCA_W, data=data, headers={
                **BROWSER, "Content-Type": "application/x-www-form-urlencoded", "Referer": SITCA_W})
            with urllib.request.urlopen(req, timeout=60, context=ctx) as r:
                out.update(parse_sitca_week(r.read().decode("utf-8", "replace")))
        except Exception as ex:                                 # noqa: BLE001
            log(f"[heat] 投信持股比重 {ym} ✗ {type(ex).__name__}: {str(ex)[:100]}")
        time.sleep(1.0)
    return _merge("sitca", "sitca", out)


SFB_NEWS = "https://www.sfb.gov.tw/ch/home.jsp?id=95&parentpath=0,2"


def _neg(x: str) -> float | None:
    """新聞稿數字：括號＝負數，千分位逗號。"""
    s = x.strip()
    v = _num(s.strip("()（）"))
    return None if v is None else (-v if s.startswith(("(", "（")) else v)


def parse_sfb_flow(txt: str) -> dict:
    """證期局「外資及陸資投資國內證券情形」新聞稿 PDF 文字 → {YYYY-MM: [單月淨匯入, 月底累計淨匯入]}（億美元，外資及陸資合計）；
    累計表另給前一個月底的累計（單月那欄留 None）。"""
    s = re.sub(r"\s+", " ", txt)
    m = re.search(r"(\d{2,3})\s*年\s*(\d{1,2})\s*月份淨匯\(出\)入情形", s)
    if not m:
        return {}
    y, mo = int(m.group(1)) + 1911, int(m.group(2))
    ym = f"{y:04d}-{mo:02d}"
    py, pm = (y, mo - 1) if mo > 1 else (y - 1, 12)
    num = r"\(?-?[\d,]+\.\d+\)?"
    out: dict = {}
    seg = s[m.end():]
    a = re.search(rf"合計\s*({num})\s*({num})", seg)                         # （一）單月、今年累計
    b = re.search(rf"累計淨匯\(出\)入情形.*?合計\s*({num})\s*({num})\s*({num})", seg)   # （二）月底累計、前月底累計、增減
    if a:
        out[ym] = [_neg(a.group(1)), None]
    if b:
        out.setdefault(ym, [None, None])[1] = _neg(b.group(1))
        out[f"{py:04d}-{pm:02d}"] = [None, _neg(b.group(2))]
    return out


def sfb_flow() -> int:
    """新聞稿列表找「外資新聞稿」連結（只連到最新一期）→ PDF（pypdf 取文字）→ sfbflow；已有那個月的單月值就不抓 PDF。"""
    import html as _h
    h = _get(SFB_NEWS, timeout=60).decode("utf-8", "replace")
    links = [(_h.unescape(u), _plain(t)) for u, t in re.findall(r'<a\b[^>]*?href="([^"]+)"[^>]*>(.*?)</a>', h, re.S | re.I)]
    hit = next(((u, t) for u, t in links if "外資新聞稿" in t), None)
    if not hit:
        raise RuntimeError("新聞稿列表沒有「外資新聞稿」連結")
    u, t = hit
    mm = re.search(r"(\d{2,3})年(\d{1,2})月", t)
    old = HD.load("sfbflow")
    if mm and (old.get(f"{int(mm.group(1)) + 1911:04d}-{int(mm.group(2)):02d}") or [None])[0] is not None:
        return 0
    url = urllib.parse.quote(urllib.parse.urljoin(SFB_NEWS, u), safe=":/?&=%")
    import pypdf
    raw = _get(url, timeout=90)
    txt = "".join(p.extract_text() or "" for p in pypdf.PdfReader(io.BytesIO(raw)).pages)
    new = parse_sfb_flow(txt)
    if not new:
        raise RuntimeError(f"新聞稿 PDF 解析不到淨匯入（{len(txt)} 字）")
    out = {k: list(v) for k, v in old.items()}
    for k, v in new.items():                                    # 逐欄合併：前一個月只補累計、不蓋單月
        cur = out.setdefault(k, [None, None])
        for j, x in enumerate(v):
            if x is not None:
                cur[j] = x
    return _merge("sfbflow", "sfb", out)


SFB_MANUAL = Path(__file__).resolve().parents[2] / "config" / "sfb_flow.json"


def sfb_manual() -> int:
    """證期局、金管會網站對 CI 固定回 403（2026-12 起）→ 每月一個數字，照中央社與聯合轉載的金管會數字人工記在 config/sfb_flow.json
    （兩個來源才收），只補還沒有的，不蓋證期局抓到的。"""
    if not SFB_MANUAL.exists():
        return 0
    old = HD.load("sfbflow")
    out = {}
    for ym, x in (json.loads(SFB_MANUAL.read_text(encoding="utf-8")).get("items") or {}).items():
        cur = list(old.get(ym) or [None, None])
        if re.match(r"^\d{4}-\d{2}$", ym) and len(x.get("src") or []) >= 2 and cur[0] is None and _num(str(x.get("v"))) is not None:
            out[ym] = [float(x["v"]), cur[1]]
    return _merge("sfbflow", "sfb+news", out)


def months_from(a: str, z: date | None = None) -> list[str]:
    z = z or today_tw()
    y, m = int(a[:4]), int(a[5:7])
    out = []
    while (y, m) <= (z.year, z.month):
        out.append(f"{y:04d}-{m:02d}")
        y, m = (y + (m == 12), m % 12 + 1)
    return out


# ── 廣度：上市櫃日線自算（heatdata.breadth） ─────────────────────────────

def breadth_update(force: bool = False) -> int:
    """官方分片有比現存廣度更新的交易日才重算（v3px 面板＋分片接續，約 1 分鐘）；force＝整段重算。"""
    from . import bt3d, store
    from . import brearlyspec as BS
    old = HD.load("breadth")
    have_early = bool(store.dates("early"))
    from . import twearly
    need_early = have_early and (not old or min(old) > twearly.TW_START[:7] + "-31")   # 早年資料有了、廣度最早一天還在 2004-02 之後＝還沒接，這一輪要重算
    if not force and not need_early and old and max(old) >= max(store.dates("mkt") or [""]):
        return 0                                          # 最新的分片已算過（一天好幾班，不必每班重讀分片）
    SP = HD.ShardPanel()
    if not force and not need_early and old and SP.cal and max(old) >= SP.cal[-1]:
        return 0
    P = bt3d.Panel()
    HD.extend(P, SP)
    b = HD.breadth(P)
    new = {d: [b[k][i] for k in ("adv", "dec", "above", "n60", "hi", "lo", "n250")] for i, d in enumerate(b["cal"])}
    new = {d: v for d, v in new.items() if v[0] + v[1] > 0}
    if have_early:                                        # 早年廣度（brearlyspec）：2013 下半年兩邊比對過才接
        early = HD.early_counts()
        chk = HD.splice_check(early, new)
        HD.save("breadth_check", "early vs v3px", {"ver": [BS.VER], **{k: [v] for k, v in chk.items()}})
        log(f"[heat] 早年廣度比對：{chk}")
        if chk.get("ok"):
            return _replace("breadth", "early+v3px+mkt", HD.splice(early, new))
        log("[heat] 早年廣度和現在的差太多，這一輪先不接（見 data/lab/heat/breadth_check）")
    return _replace("breadth", "v3px+mkt", new)


def bdepth_update(force: bool = False) -> int:
    """寬度與深度（sigspec VER 25 第 4.15 節、breadthspec VER 1）：台股大型股撐盤、一般股票離 200 日線 → data/lab/heat/bdepth
    （{日期: [大型股撐盤, 離 200 日線]}，breadth.tw_bdepth：v3px 面板＋分片接續＋加權報酬指數，約 1 分鐘）。
    官方分片有更新的交易日、或最新一天的大型股撐盤還在等報酬指數，才重算；force＝整段重算。"""
    from . import breadth as BDP
    from . import bt3d, store
    old = HD.load("bdepth")
    if not force and old:
        z = max(old)
        tr = (store.read_json("v3_tr.json", {}) or {}).get("q") or {}
        if z >= max(store.dates("mkt") or [""]) and ((old[z] or [None])[0] is not None or z not in tr):
            return 0                                      # 最新的分片已算過，報酬指數也沒有新的
    SP = HD.ShardPanel()
    P = bt3d.Panel()
    HD.extend(P, SP)
    return _replace("bdepth", "v3px+mkt+v3_tr", BDP.tw_bdepth(P))


# ── 面向指標盤查的新來源（docs/lab_dims_plan.md 第 3、8 節；探針 CI run 42537259417） ─────────────

LARGE_START = date(2004, 7, 1)
LARGE_CODES = ("TX", "MTX")
# 證交所說「查詢日期小於94年7月1日」，但 2026-11-09 回補第 1 輪：2005-07～2012-03 約 350 個週資料點全部是空表，
# 第一筆有資料的是 2012-03-23 → 從 2012-03 起補，省掉每輪約 30 分鐘的空查詢
SBL_START = "2012-03-01"
DT_START = "2014-01-06"                                    # 現股當沖開放日
LARGE_URL = "https://www.taifex.com.tw/cht/3/largeTraderFutDown?queryStartDate={a}&queryEndDate={z}"
SBL_URL = "https://www.twse.com.tw/rwd/zh/marginTrading/TWT93U?date={d}&response=json"
DT_URL = "https://www.twse.com.tw/rwd/zh/dayTrading/TWTB4U?date={d}&selectType=All&response=json"
_CODE = re.compile(r"^[0-9A-Z]{4,6}$")


def parse_large(txt: str) -> dict:
    """大額交易人未沖銷部位（期貨）CSV（cp950）→ {日期: {商品: {類別: [前五大買, 前五大賣, 前十大買, 前十大賣, 全市場]}}}。
    欄位：日期、商品代號、商品名稱、到期月份（999999＝全部月份）、交易人類別（0 全部、1 特定法人）、五個口數。"""
    out: dict = {}
    for ln in txt.splitlines():
        c = [x.strip() for x in ln.split(",")]
        if len(c) < 10:
            continue
        m = re.match(r"^(\d{4})/(\d{1,2})/(\d{1,2})$", c[0])
        if not m or c[1] not in LARGE_CODES or c[3] != "999999" or c[4] not in ("0", "1"):
            continue
        vals = [_num(x) for x in c[5:10]]
        if any(v is None for v in vals):
            continue
        d = f"{int(m.group(1)):04d}-{int(m.group(2)):02d}-{int(m.group(3)):02d}"
        out.setdefault(d, {}).setdefault(c[1], {})[c[4]] = [int(v) for v in vals]
    return out


def _large_get(a: date, z: date) -> dict:
    txt = _get(LARGE_URL.format(a=f"{a:%Y/%m/%d}", z=f"{z:%Y/%m/%d}"), timeout=60).decode("cp950", "replace")
    return parse_large(txt)


def taifex_large(a: date, z: date | None = None, budget_s: float = 900) -> int:
    """每月一請求（起訖一個月）；如果期交所只回第一天（不吃區間），那個月改成一天一請求（用加權指數的交易日）。"""
    z = z or today_tw()
    out: dict = {}
    t0 = time.time()
    have = _have_months("large")
    cal = sorted(HD.load("taiex"))
    for y, m in _months(a, z):
        if time.time() - t0 > budget_s:
            log("[heat] 大額交易人回補時間到，下一輪續補")
            break
        if _skip_month(have, y, m, z):
            continue
        s = date(y, m, 1)
        e = min(date(y + (m == 12), m % 12 + 1, 1) - timedelta(days=1), z)
        try:
            got = _large_get(s, e)
        except Exception as ex:                           # noqa: BLE001
            log(f"[heat] 大額交易人 {y}-{m:02d} ✗ {str(ex)[:80]}")
            time.sleep(1)
            continue
        days = [d for d in cal if s.isoformat() <= d <= e.isoformat()]
        if len(got) <= 1 < len(days):                     # 不吃區間 → 逐日
            for d in days:
                if d in got or time.time() - t0 > budget_s:
                    continue
                try:
                    got.update(_large_get(date.fromisoformat(d), date.fromisoformat(d)))
                except Exception as ex:                   # noqa: BLE001
                    log(f"[heat] 大額交易人 {d} ✗ {str(ex)[:80]}")
                time.sleep(0.5)
        out.update(got)
        time.sleep(0.5)
    return _merge("large", "taifex", out)


def parse_sbl(doc: dict) -> list | None:
    """TWT93U（JSON）→ [融券今日餘額合計, 借券賣出當日餘額合計, 檔數]（股）。欄位照名稱找：第一組「今日餘額」＝融券、「當日餘額」＝借券賣出。"""
    f = doc.get("fields") or []
    rows = doc.get("data") or []
    if "今日餘額" not in f or "當日餘額" not in f or not rows:
        return None
    i, j = f.index("今日餘額"), f.index("當日餘額")
    a = b = n = 0
    for r in rows:
        if len(r) <= max(i, j) or not _CODE.match(str(r[0]).strip()):
            continue                                       # 合計列、說明列
        x, y = _num(r[i]), _num(r[j])
        if x is None or y is None:
            continue
        a, b, n = a + x, b + y, n + 1
    return [a, b, n] if n else None


def parse_daytrade(doc: dict) -> list | None:
    """TWTB4U（JSON）→ [當沖成交股數占市場%, 買進金額占市場%, 賣出金額占市場%, 買進金額(元)]（「當日沖銷交易統計資訊」那一表）。"""
    keys = ("當日沖銷交易總成交股數占市場比重%", "當日沖銷交易總買進成交金額占市場比重%",
            "當日沖銷交易總賣出成交金額占市場比重%", "當日沖銷交易總買進成交金額")
    for t in doc.get("tables") or []:
        f = t.get("fields") or []
        if all(k in f for k in keys) and t.get("data"):
            r = t["data"][0]
            v = [_num(r[f.index(k)]) if f.index(k) < len(r) else None for k in keys]
            return v if v[0] is not None else None
    return None


def twse_days(name: str, url: str, parse, days: list[str], budget_s: float = 1500) -> int:
    """證交所逐日一請求（{d}＝YYYYMMDD），每請求間隔 3.5 秒；時間到就停、下一輪續補。"""
    out: dict = {}
    t0 = time.time()
    for d in days:
        if time.time() - t0 > budget_s:
            log(f"[heat] {name} 回補時間到（還有 {len(days) - len(out)} 天），下一輪續補")
            break
        try:
            v = parse(json.loads(_get(url.format(d=d.replace("-", "")), timeout=40).decode("utf-8")))
            if v is not None:
                out[d] = v
        except Exception as ex:                               # noqa: BLE001
            log(f"[heat] {name} {d} ✗ {str(ex)[:80]}")
        time.sleep(3.5)
    return _merge(name, "twse", out)


def twse_sbl(days: list[str], budget_s: float = 1500) -> int:
    return twse_days("sbl", SBL_URL, parse_sbl, days, budget_s)


def twse_daytrade(days: list[str], budget_s: float = 1500) -> int:
    return twse_days("daytrade", DT_URL, parse_daytrade, days, budget_s)
