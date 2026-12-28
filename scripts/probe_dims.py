#!/usr/bin/env python3
"""面向指標盤查：新資料來源探針（docs/lab_dims_plan.md；只在 CI 跑、只印不存檔、不算任何指標值或成績）。

使用者 2026-11-08：「你的投資面向分數我覺得不夠完整，像是籌碼面應該還要加入融資維持率之類的吧？幫我深度盤查各面向應該要加入什麼指標」。
寫規格之前先知道哪些來源拿得到、從哪天起、多久一次：每個網址印 HTTP 狀態、大小、前幾行或欄位、找得到的最早／最晚日期。

  python3 scripts/probe_dims.py            # lab_backfill.yml 的 dimsprobe 模式（.ping/lab 第一行 dimsprobe）
  python3 scripts/probe_dims.py tw us      # 只跑某幾組
"""
from __future__ import annotations

import json
import os
import re
import ssl
import sys
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"
TWCA = ROOT / "config" / "certs" / "twca_ssl_ca.pem"


def _ctx(tw: bool) -> ssl.SSLContext | None:
    if not tw:
        return None
    try:
        import certifi
        c = ssl.create_default_context(cafile=certifi.where())
        if TWCA.exists():
            c.load_verify_locations(cafile=str(TWCA))
        return c
    except Exception:                                     # noqa: BLE001
        return None


def get(url: str, tw: bool = False, timeout: int = 60, data: bytes | None = None, headers: dict | None = None) -> tuple[int, bytes]:
    req = urllib.request.Request(url, data=data, headers={"User-Agent": UA, "Accept": "*/*", **(headers or {})})
    try:
        with urllib.request.urlopen(req, timeout=timeout, context=_ctx(tw)) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        try:
            return e.code, e.read()[:300]
        except Exception:                                 # noqa: BLE001
            return e.code, b""
    except Exception as e:                                # noqa: BLE001
        return -1, f"{type(e).__name__}: {e}".encode()


DATE_RE = re.compile(rb"(19[5-9]\d|20[0-3]\d)[-/.]?(0[1-9]|1[0-2])(?:[-/.]?(0[1-9]|[12]\d|3[01]))?")
ROC_RE = re.compile(r"\b(\d{2,3})/(\d{2})/(\d{2})\b")


def show(title: str, url: str, tw: bool = False, n: int = 300, data: bytes | None = None, headers: dict | None = None) -> bytes:
    st, b = get(url, tw=tw, data=data, headers=headers)
    ds = sorted({m.group(0).decode()[:7].replace("/", "-").replace(".", "-") for m in DATE_RE.finditer(b[:5_000_000])})
    print(f"\n--- {title}\n    {url}\n    狀態 {st}，{len(b):,} bytes，年月 {ds[0] if ds else '—'} ～ {ds[-1] if ds else '—'}（{len(ds)} 個）", flush=True)
    txt = b[:n].decode("utf-8", "replace") if not b[:4] in (b"PK\x03\x04", b"\xd0\xcf\x11\xe0") else f"(二進位檔 {b[:4]!r})"
    print("    " + txt.replace("\n", " ⏎ ")[:n], flush=True)
    return b


def head(t: str) -> None:
    print("\n" + "=" * 10, t, "=" * 10, flush=True)


def tw() -> None:
    head("台股：籌碼、資金、基本面的新來源")
    # 證交所 OpenAPI 目錄：找當沖、開戶、借券、本益比、投資人類別
    st, b = get("https://openapi.twse.com.tw/v1/swagger.json", tw=True)
    print(f"\n--- 證交所 OpenAPI 目錄 狀態 {st}，{len(b):,} bytes")
    try:
        doc = json.loads(b.decode("utf-8"))
        for p, v in (doc.get("paths") or {}).items():
            s = json.dumps(v, ensure_ascii=False)
            if any(k in s for k in ("當沖", "開戶", "借券", "本益比", "投資人", "自然人", "融資", "週轉", "市值")):
                summ = next((x.get("summary") for x in v.values() if isinstance(x, dict)), "")
                print(f"    {p}  {summ}")
    except Exception as e:                                # noqa: BLE001
        print("    解析失敗", e)
    for d in ("20140106", "20170502", "20261106"):
        show(f"證交所 當日沖銷交易統計 TWTB4U {d}", f"https://www.twse.com.tw/rwd/zh/dayTrading/TWTB4U?date={d}&selectType=All&response=json", tw=True, n=500)
    for d in ("20050103", "20160104", "20261106"):
        show(f"證交所 融券借券賣出餘額 TWT93U {d}", f"https://www.twse.com.tw/rwd/zh/marginTrading/TWT93U?date={d}&response=json", tw=True, n=400)
    show("證交所 融資融券彙總 MI_MARGN 2001-01-03（全市場）", "https://www.twse.com.tw/rwd/zh/marginTrading/MI_MARGN?date=20010103&selectType=MS&response=json", tw=True, n=500)
    # 期交所：三大法人期貨、選擇權的最早一天；大額交易人
    for a, z in (("2007/07/02", "2007/07/31"), ("2012/01/02", "2012/01/31")):
        show(f"期交所 三大法人 期貨（臺指期）{a}", f"https://www.taifex.com.tw/cht/3/futContractsDateDown?queryStartDate={a}&queryEndDate={z}&commodityId=TXF", tw=True, n=400)
        show(f"期交所 三大法人 選擇權（臺指選）{a}", f"https://www.taifex.com.tw/cht/3/callsAndPutsDateDown?queryStartDate={a}&queryEndDate={z}&commodityId=TXO", tw=True, n=400)
    for a in ("2004/07/01", "2010/01/04", "2026/11/06"):
        show(f"期交所 大額交易人未沖銷部位（期貨）{a}", f"https://www.taifex.com.tw/cht/3/largeTraderFutDown?queryStartDate={a}&queryEndDate={a}", tw=True, n=500)
    # 國發會 PMI 檔：看裡面有沒有非製造業 NMI
    from arm.lab import heatfetch as HF
    show("國發會 PMI／NMI 下載檔", HF.NDC_PMI, tw=True, n=800)
    # 櫃買指數（Yahoo）
    show("Yahoo ^TWOII 櫃買指數", "https://query1.finance.yahoo.com/v8/finance/chart/%5ETWOII?range=max&interval=1mo", n=300)
    # 央行統計資料庫：列舉表名找「劃撥」「證券」「交割」「重貼現」
    head("央行統計資料庫 DataAPI 表名")
    for pre, rng in (("EF", range(1, 81)), ("EG", range(1, 61)), ("EH", range(1, 21))):
        for i in rng:
            f = f"{pre}{i:02d}M01"
            st, b = get(f"https://cpx.cbc.gov.tw/API/DataAPI/Get?FileName={f}", tw=True, timeout=40)
            if st != 200 or len(b) < 50:
                continue
            t = b[:4000].decode("utf-8", "replace")
            names = re.findall(r'"(?:TableName|Title|title|Name)"\s*:\s*"([^"]+)"', t)[:2]
            hit = any(k in t for k in ("劃撥", "交割", "證券", "重貼現", "利率", "股價"))
            if hit or names:
                cols = re.findall(r'"([^"]{2,30})"', t)[:14]
                print(f"    {f}  {'★' if hit else ' '} {' / '.join(names)}  欄：{' | '.join(cols)[:220]}", flush=True)


def us() -> None:
    head("美股：情緒籌碼、資金、基本面的新來源")
    show("FINRA 融資餘額頁", "https://www.finra.org/finra-data/browse-catalog/margin-statistics", n=200)
    st, b = get("https://www.finra.org/finra-data/browse-catalog/margin-statistics")
    for u in sorted(set(re.findall(rb'href="([^"]+\.xlsx?)"', b)))[:5]:
        u = u.decode()
        u = u if u.startswith("http") else "https://www.finra.org" + u
        show("FINRA 融資餘額 Excel", u, n=120)
    show("AAII 散戶情緒調查 Excel", "https://www.aaii.com/files/surveys/sentiment.xls", n=120)
    st, b = get("https://naaim.org/programs/naaim-exposure-index/")
    print(f"\n--- NAAIM 頁 狀態 {st}，{len(b):,} bytes")
    for u in sorted(set(re.findall(rb'href="([^"]+\.(?:xlsx?|csv))"', b)))[:5]:
        show("NAAIM 經理人持股水位", u.decode(), n=120)
    show("CBOE 股票選擇權 P/C（2006～2019 檔）", "https://cdn.cboe.com/resources/options/volume_and_call_put_ratios/equitypc.csv", n=300)
    show("CBOE 全部 P/C（檔）", "https://cdn.cboe.com/resources/options/volume_and_call_put_ratios/totalpc.csv", n=200)
    show("CBOE 每日市場統計 2026-11-06", "https://www.cboe.com/us/options/market_statistics/daily/?dt=2026-11-06", n=200)
    for s in ("%5ESKEW", "%5EVVIX", "%5EVIX9D"):
        show(f"Yahoo {s}", f"https://query1.finance.yahoo.com/v8/finance/chart/{s}?range=max&interval=1mo", n=200)
    show("芝加哥聯準銀行 NFCI 金融情勢", "https://www.chicagofed.org/-/media/publications/nfci/nfci-data-series-csv.csv", n=300)
    for sid in ("NFCI", "PERMIT", "PAYEMS", "BAMLH0A0HYM2", "DRTSCILM", "BOGZ1FL663067003Q", "TOTBKCR"):
        show(f"FRED {sid}", f"https://fred.stlouisfed.org/graph/fredgraph.csv?id={sid}", n=160)
    show("Baker–Wurgler 投資人情緒", "https://pages.stern.nyu.edu/~jwurgler/data/Investor_Sentiment_Data_20190327_POST.xlsx", n=80)
    show("DBnomics FED 搜尋 margin", "https://api.db.nomics.world/v22/search?q=margin%20debt&limit=5", n=600)


def nfci() -> None:
    """NFCI CSV 只到 2026-04-24（2026-11-09 回補看到）：找現行的下載檔、試加參數避開快取。"""
    import time as _t
    head("芝加哥聯準銀行 NFCI 現行下載檔")
    base = "https://www.chicagofed.org/-/media/publications/nfci/nfci-data-series-csv.csv"
    for u in (base, f"{base}?v={int(_t.time())}", base.replace("-csv.csv", "-xlsx.xlsx"),
              "https://www.chicagofed.org/-/media/publications/nfci/nfci-indexes-recent.csv"):
        b = show("NFCI 檔", u, n=120)
        if b[:4] != b"PK\x03\x04":
            t = b.decode("utf-8", "replace").strip().splitlines()
            print("    最後兩列：", " ⏎ ".join(t[-2:])[:200], flush=True)
    for page in ("https://www.chicagofed.org/research/data/nfci/current-data",
                 "https://www.chicagofed.org/research/data/nfci/background",
                 "https://www.chicagofed.org/publications/nfci/index"):
        st, b = get(page)
        links = sorted(set(re.findall(rb'href="([^"]*(?:nfci|NFCI)[^"]*\.(?:csv|xlsx?|txt)[^"]*)"', b)))
        print(f"\n--- 頁 {page} 狀態 {st}，{len(b):,} bytes，連結 {len(links)} 個", flush=True)
        # 第 2 輪（2026-11-09）：頁面上沒有 href 連結 → 印出所有提到 nfci、csv、xlsx 的字串（含 JSON 裡的路徑）
        bits = sorted(set(re.findall(rb'[\w/\-.:%]*(?:nfci|NFCI)[\w/\-.:%?=&]*\.(?:csv|xlsx?|txt|json)[\w?=&.%-]*', b)))
        bits += sorted(set(re.findall(rb'/-/media/[\w/\-.%]+', b)))[:20]
        for x in bits[:30]:
            print("    字串：", x.decode("utf-8", "replace")[:160], flush=True)
        for m in re.findall(rb'(?:[A-Z][a-z]+ \d{1,2}, 20\d\d)', b)[:6]:
            print("    日期字樣：", m.decode(), flush=True)
        for u in links[:8]:
            u = u.decode()
            u = u if u.startswith("http") else "https://www.chicagofed.org" + u
            bb = show("  連結", u, n=80)
            if bb[:4] != b"PK\x03\x04":
                t = bb.decode("utf-8", "replace").strip().splitlines()
                print("    最後一列：", (t[-1] if t else "")[:160], flush=True)
    # 第 3 輪：頁面靠 fedrelease.js 載入資料 → 印出 JS 裡的網址與路徑
    st, b = get("https://www.chicagofed.org/-/media/admin/scripts/fedrelease/fedrelease.js")
    print(f"\n--- fedrelease.js 狀態 {st}，{len(b):,} bytes", flush=True)
    for x in sorted(set(re.findall(rb'(?:https?://[\w.\-/%?=&]+|/(?:api|-/media|data|research)[\w.\-/%?=&{}$]*)', b)))[:40]:
        print("    路徑：", x.decode("utf-8", "replace")[:160], flush=True)
    for m in re.finditer(rb'(?:ajax|fetch|getJSON|url)\s*[:(]\s*[^,;]{0,160}', b):
        print("    呼叫：", m.group(0).decode("utf-8", "replace")[:180], flush=True)
    show("DBnomics 搜尋 NFCI", "https://api.db.nomics.world/v22/search?q=NFCI&limit=5", n=800)
    show("DBnomics 搜尋 national financial conditions", "https://api.db.nomics.world/v22/search?q=national%20financial%20conditions&limit=5", n=800)


def nfci_browser() -> None:
    """第 4 輪（2026-11-09，使用者同意）：一般下載找不到現行資料 → 用無頭瀏覽器（runner 內建 Chrome）開現行網頁，
    記下它載入的每個資料請求（網址、狀態、類型、大小），內容提到 NFCI 或像資料表的印前面一段。只印不存。"""
    from playwright.sync_api import sync_playwright
    pages = ("https://www.chicagofed.org/research/data/nfci/current-data",
             "https://www.chicagofed.org/research/data/nfci/background")
    skip = re.compile(r"\.(?:png|jpe?g|gif|svg|woff2?|ttf|ico|css)(?:\?|$)|google|doubleclick|analytics|siteimprove|facebook|twitter|linkedin", re.I)
    with sync_playwright() as p:
        b = p.chromium.launch(channel="chrome", headless=True)
        for url in pages:
            print(f"\n=== 無頭瀏覽器開 {url}", flush=True)
            pg = b.new_page(user_agent=UA)
            seen = []

            def on_resp(r, seen=seen):
                if skip.search(r.url):
                    return
                ct = (r.headers or {}).get("content-type", "")
                try:
                    body = r.body() if r.request.resource_type in ("xhr", "fetch", "document", "other", "script") else b""
                except Exception:                         # noqa: BLE001
                    body = b""
                seen.append((r.url, r.status, ct, r.request.resource_type, body))
            pg.on("response", on_resp)
            try:
                pg.goto(url, wait_until="networkidle", timeout=90_000)
                pg.wait_for_timeout(8_000)
            except Exception as e:                        # noqa: BLE001
                print("  開頁失敗：", repr(e)[:300], flush=True)
            for u, st, ct, rt, body in seen:
                print(f"  {st} {rt:8s} {ct[:40]:40s} {len(body):>9,}  {u[:180]}", flush=True)
            for u, st, ct, rt, body in seen:
                t = body[:200_000].decode("utf-8", "replace")
                if rt in ("xhr", "fetch", "other") or re.search(r"(?i)nfci", u) or ("json" in ct or "csv" in ct):
                    if re.search(r"(?i)nfci|anfci|\d{4}-\d{2}-\d{2}|\d{1,2}/\d{1,2}/\d{4}", t):
                        dates = re.findall(r"\d{4}-\d{2}-\d{2}|\d{1,2}/\d{1,2}/\d{4}", t)
                        print(f"\n--- {u[:200]}（{len(body):,} bytes，日期 {len(dates)} 個，"
                              f"最早 {dates[0] if dates else '—'}、最後 {dates[-1] if dates else '—'}）", flush=True)
                        print("   ", t[:700].replace("\n", " | "), flush=True)
            try:
                txt = pg.inner_text("body")
                i = max(0, txt.find("NFCI") - 200)
                print("\n  頁面文字：", re.sub(r"\s+", " ", txt[i:i + 1500]), flush=True)
            except Exception as e:                        # noqa: BLE001
                print("  讀頁面文字失敗：", repr(e)[:200], flush=True)
            pg.close()
        b.close()


def nfci_api() -> None:
    """第 5 輪（2026-11-09）：第 4 輪無頭瀏覽器看到網頁改從 data.chicagofed.org 的清單、api.data.chicagofed.org 的 CSV 載入
    → 用一般下載（不開瀏覽器）確認每天抓得到：印清單全文、各 CSV 的狀態、表頭、最後幾列。只印不存。"""
    st, b = get("https://data.chicagofed.org/cfed-drm-chicago/NFCI")
    print(f"\n--- 清單 狀態 {st}，{len(b):,} bytes\n", b[:4000].decode("utf-8", "replace"), flush=True)
    urls = []
    try:
        urls = [u for u in json.loads(b.decode("utf-8")).get("data", {}).values() if isinstance(u, str) and u.endswith(".csv")]
    except ValueError:
        pass
    for u in sorted(set(urls) | {"https://api.data.chicagofed.org/NFCI/nfci-chart-series-csv.csv",
                                 "https://api.data.chicagofed.org/NFCI/nfci-data-series-csv.csv"}):
        st, b = get(u)
        lines = b.decode("utf-8", "replace").strip().splitlines()
        print(f"\n--- {u}\n    狀態 {st}，{len(b):,} bytes，{len(lines)} 列", flush=True)
        for ln in lines[:2] + ["…"] + lines[-4:]:
            print("   ", ln[:200], flush=True)


def h41() -> None:
    """聯準會 H.4.1（資產負債表週報）官方網頁：DBnomics 轉載會停（2026-11-04 之後一個月、12-09 之後），找第二個來源。
    看目錄頁列到哪一期、每期網頁長什麼樣；總資產、財政部帳戶、逆回購（其他）三個數字要和已有的 us_h41 對得起來。"""
    head("聯準會 H.4.1 官方網頁")
    base = "https://www.federalreserve.gov/releases/h41/"
    b = show("目錄頁", base, n=200)
    rel = sorted(set(re.findall(rb"/releases/h41/(20\d{6})/", b)))
    print("    目錄頁列的期別（最後 8 個）", [x.decode() for x in rel[-8:]], flush=True)
    for u in ("current/default.htm", "current/h41.htm", "current/", "current/h41.txt", "current/h41.pdf",
              "20261217/default.htm", "20261217/h41.htm", "20261217/", "20261210/default.htm", "20261210/", "20261203/"):
        b = show(u, base + u, n=120)
        if b[:4] == b"%PDF":
            continue
        t = re.sub(r"<[^>]+>", " ", b.decode("utf-8", "replace"))
        t = re.sub(r"&nbsp;|&#160;", " ", t)
        t = re.sub(r"\s+", " ", t)
        for k in ("Release Date", "Week ended", "Total assets", "U.S. Treasury, General Account", "Treasury General Account",
                  "Reverse repurchase agreements", "Others"):
            for m in list(re.finditer(re.escape(k), t, re.I))[:3]:
                print(f"      [{k}] …{t[max(0, m.start() - 20):m.end() + 130]}", flush=True)
    head("備用：財政部每日現金、紐約聯準銀行逆回購")
    show("財政部 DTS 現金餘額", "https://api.fiscaldata.treasury.gov/services/api/fiscal_service/v1/accounting/dts/operating_cash_balance"
         "?filter=record_date:gte:2026-12-14&page[size]=20", n=900)
    show("紐約聯準銀行 逆回購", "https://markets.newyorkfed.org/api/rp/reverserepo/propositions/search.json?startDate=2026-12-07&endDate=2026-12-22", n=600)


def h41_check() -> None:
    """官方網頁解析出來的三個數字，和已有的 us_h41（DBnomics）逐期比對；再跑一次真的補法。只印不存。"""
    from datetime import date, timedelta
    from arm.lab import heatdata as HD, heatfetch_us as U
    head("H.4.1 官方網頁 vs 已有的資料")
    have = HD.load("us_h41")
    same = n = 0
    for w in sorted(have)[-30:]:
        got = None
        for k in (1, 2, 0):
            st, b = get(U.H41_PAGE.format(p=(date.fromisoformat(w) + timedelta(days=k)).strftime("%Y%m%d")), timeout=45)
            if st != 200:
                continue
            try:
                got = U.parse_h41(b.decode("utf-8", "replace"))
            except RuntimeError as e:
                print("   ", w, k, e, flush=True)
                continue
            if got[0] == w:
                break
        n += 1
        ok = bool(got) and got[0] == w and got[1] == have[w]
        same += ok
        print(f"    {w} {'一樣' if ok else '✗ 不一樣'} 已有 {have[w]} 官方 {got}", flush=True)
    print(f"    {n} 期裡 {same} 期三個數字都一樣", flush=True)
    cut = {k: v for k, v in have.items() if k <= sorted(have)[-4]}
    print("    假裝轉載站停了 3 週：", U.h41_official(cut), "\n    真的要補的：", U.h41_official(have), flush=True)


def small_check() -> None:
    """2026-12-22 盤查的小問題：Shiller 抓對檔案沒有、現有成分股名單接得上沒有。用真的程式跑，只印不存。"""
    from arm.clock import today_tw
    from arm.lab import fwdfetch as F, heatdata as HD, heatfetch_us as U, insider as I
    head("Shiller")
    U._replace = lambda k, src, new: print("    ", k, len(new), {m: new[m] for m in sorted(new)[-4:]}, flush=True)
    U.shiller()
    old = HD.load("us_shiller")
    print("     已有", {m: old[m] for m in sorted(old)[-3:]}, flush=True)
    head("成分股")
    c = F.constituents(today_tw().isoformat())
    M = I.load_members()
    sp = I.carry_spans(M["spx"], c.get("spx_added") or {}, today_tw().isoformat())
    print("     S&P 500 現有", len(c.get("spx") or []), "加入日", sum(1 for v in (c.get("spx_added") or {}).values() if v), flush=True)
    if sp:
        k = {tuple(r) for r in M["spx"]}
        print("     期間異動", [r for r in sp if tuple(r) not in k], flush=True)
    old = set(((F.load_us() or {}).get("const") or {}).get("ndx") or [])
    nx = set(c.get("ndx") or [])
    print("     那斯達克 100", len(nx), "多", sorted(nx - old)[:12] if old else "（沒有舊名單可比）", "少", sorted(old - nx)[:12], flush=True)


def nasdaq() -> None:
    """2026-12-17 起 api.nasdaq.com 從 CI 一律逾時：是網路不通、還是連上了不回？順便看能替代的公開檔。只印不存。"""
    import subprocess
    head("api.nasdaq.com 卡在哪一步（連線、加密、等第一個字，秒）")
    fmt = "%{http_code} h%{http_version} 連線%{time_connect} 加密%{time_appconnect} 第一個字%{time_starttransfer} 全部%{time_total} %{size_download}B\\n"
    urls = (("api 首頁", "https://api.nasdaq.com/"), ("財報行事曆", "https://api.nasdaq.com/api/calendar/earnings?date=2026-12-22"),
            ("經濟行事曆", "https://api.nasdaq.com/api/calendar/economicevents?date=2026-12-22"),
            ("那斯達克 100", "https://api.nasdaq.com/api/quote/list-type/nasdaq100"),
            ("網站首頁", "https://www.nasdaq.com/"),
            ("交易所代號檔（公開下載）", "https://www.nasdaqtrader.com/dynamic/SymDir/nasdaqlisted.txt"),
            ("其他交易所代號檔（公開下載）", "https://www.nasdaqtrader.com/dynamic/SymDir/otherlisted.txt"))
    for name, u in urls:
        r = subprocess.run(["curl", "-sS", "-m", "15", "-o", "/tmp/nq.out", "-w", fmt, "-H", "Accept: application/json, text/plain, */*", u],
                           capture_output=True, text=True)
        print("   ", name, r.stdout.strip(), r.stderr.strip()[:120], flush=True)
        if "代號檔" in name:
            print("      ", open("/tmp/nq.out", encoding="utf-8", errors="replace").read()[:260].replace("\n", " / "), flush=True)


def blocked() -> None:
    """2026-12-22：勞工部、證期局、金管會的網站對 CI 固定回 403，FRED 下載頁逾時。官方正式介面（要金鑰）連得到嗎？只印不存。"""
    import time
    head("官方正式介面（沒帶金鑰：回 400／401／403 帶說明＝連得到）")
    for name, u in (("FRED 正式介面", "https://api.stlouisfed.org/fred/series/observations?series_id=ICNSA&file_type=json"),
                    ("勞工部正式介面", "https://apiprod.dol.gov/v4/datasets"),
                    ("勞工部正式介面（首頁）", "https://dataportal.dol.gov/")):
        t0 = time.time()
        try:
            st, b = get(u, timeout=25)
        except Exception as e:                                # noqa: BLE001
            st, b = -1, str(e).encode()
        print("   ", name, st, f"{time.time() - t0:.0f}s", b[:260].decode("utf-8", "replace").replace("\n", " "), flush=True)
    from arm.lab import heatdata as HD, heatfetch_us as U
    try:                                                      # 有金鑰時：和已有的逐週比，再看真的會補哪幾週（不存）
        d, have = U.fred("ICNSA", "2024-01-01"), HD.load("us_claims")
        k = [x for x in sorted(have) if x in d]
        df = sorted(abs(d[x] / have[x] - 1) for x in k)
        print("     FRED ICNSA", len(d), "週，和已有的比", len(k), "週：中位數差", f"{df[len(df) // 2]:.3%}", "最多", f"{df[-1]:.2%}", flush=True)
        U._merge = lambda n, src, new: print("     會補", new, flush=True) or len(new)
        U.claims_fred()
    except Exception as e:                                    # noqa: BLE001
        print("     FRED ICNSA", type(e).__name__, str(e)[:200], flush=True)


def twcal() -> None:
    """證交所隔年休市表的原文（2027 年 1～3 月）：核對「最後交易日」那一列的說明欄寫什麼。"""
    from arm import http, twholidays
    doc = http.get_json(twholidays.NEXT_API.format(y=2027), retries=1, timeout=12)
    print("[twcal]", doc.get("fields"))
    for r in doc.get("data") or []:
        if any(str(r[0]).startswith(p) for p in ("2027-01", "2027-02", "2027-03", "116/0", "11601", "11602")):
            print("[twcal]", r)


def capred() -> None:
    """減資、變更面額參考價：用正式的抓取程式抓一次，和落檔 data/lab/unitchg.json 逐筆比；另試只查今天、查到未來十天。"""
    from datetime import timedelta

    from arm import clock
    from arm.lab import collect, market, store
    t = clock.today_tw()
    have = {tuple(r[:5]) for r in (store.read_json("unitchg.json", {}) or {}).get("rows") or []}
    for k, (nm, *_) in enumerate(market.UNIT_SRC):
        for a, b in ((collect.UNIT_FROM, t.isoformat()), (t.isoformat(), t.isoformat()), (t.isoformat(), (t + timedelta(days=10)).isoformat())):
            r = market.fetch_units(k, a, b)
            print(f"[capred] {nm} {a}～{b}：", "✗" if r is None else f"{len(r)} 筆", "" if a != collect.UNIT_FROM or r is None else
                  f"落檔沒有的 {[x for x in r if (*x[:4], k) not in have]}、多出來的 {[x for x in have if x[4] == k and x[0] >= a and list(x[:4]) not in [y[:4] for y in r]]}",
                  r if r and a != collect.UNIT_FROM else "")


def exright() -> None:
    """上市「權」「權息」的官方明細：用正式的抓取程式抓 divtw 裡 6/1 以來的每一筆，和官方參考價驗算，整份印出來（建初始檔用）。"""
    import json

    from arm.lab import collect, store
    print("[exright] 新增、還差", collect.update_stkdiv(limit=400), flush=True)
    rows = store.read_json("stkdiv.json", {}).get("rows") or []
    div = {(r[0], r[1]): r for _, doc in store.load("divtw") for r in doc.get("rows") or []}
    for d, c, stk, cash, sub, px in rows:
        r = div.get((d, c)) or [None] * 6
        if r[4] and r[5] and not sub and abs((r[4] - cash) / (1 + stk / 1000) / r[5] - 1) > 0.003:
            print("[exright] 和官方參考價對不上", d, c, stk, cash, r[4], r[5], flush=True)
    for k in range(0, len(rows), 12):
        print("[exright] ROW " + json.dumps(rows[k:k + 12], separators=(",", ":")), flush=True)


def mopsrev() -> None:
    """月營收：公開資訊觀測站彙總表和官方介面（已入庫的 2026-11）是不是同一份、一頁要多久、出表日期（多久更新一次）。"""
    import time

    from arm.lab import market, store
    have = (store.read("rev", "2026-11") or {}).get("s") or {}
    for mkt in ("sii", "otc"):
        got = {}
        for k in (0, 1):
            t = time.time()
            got.update(market.fetch_mops_rev(mkt, 2026, 11, k) or {})
            print(f"[mopsrev] {mkt} {k}：累計 {len(got)} 家、{time.time() - t:.0f} 秒")
        both = [c for c in got if c in have]
        diff = [(c, got[c][0], have[c][0]) for c in both if got[c][0] != have[c][0]]
        print(f"[mopsrev] {mkt} 和已入庫的比：共同 {len(both)} 家、營收不同 {len(diff)} 家 {diff[:5]}；入庫沒有的 {sorted(set(got) - set(have))[:8]}")
        for m in (11, 12):
            url = market.MOPS_REV.format(host=market.MOPS_HOSTS[0], mkt=mkt, roc=115, m=m, k=0)
            try:
                txt = market._decode(market.get_bytes(url, retries=1, timeout=25, use_cache=False))
                print(f"[mopsrev] {mkt} {m} 月 出表日期：{re.findall(r'出表日期[^<]{0,20}', txt)[:2]}、{len(market.parse_mops_rev(txt))} 家")
            except Exception as e:                        # noqa: BLE001
                print(f"[mopsrev] {mkt} {m} 月 ✗ {str(e)[:100]}")


def ptt() -> None:
    """PTT 三週都 0 則（2026-12-23）：是頁面讀不到、最新 3 頁剛好沒有，還是要改用站內搜尋。只印不寫。"""
    import urllib.parse
    from datetime import datetime, timedelta, timezone
    from arm import fundnews as N
    from arm.http import get_bytes
    tw = timezone(timedelta(hours=8))

    def show(name, url):
        try:
            h = get_bytes(url, cache_ttl=60, headers={"Cookie": "over18=1"}).decode("utf-8", "ignore")
        except Exception as e:
            print(f"  {name} 失敗：{str(e)[:160]}")
            return
        ent = N._PTT_ENT.findall(h)
        rows = [(m.group(1), re.sub(r"<[^>]+>", "", m.group(2)).strip()) for m in (N._PTT_TITLE.search(b) for b in ent) if m and m.group(2)]
        hit = [r for r in rows if N.ptt_relevant(r[1])]
        print(f"  {name}：{len(h)} 字、{len(ent)} 列、相關 {len(hit)}")
        for u, t in (hit or rows)[:6]:
            k = re.search(r"/M\.(\d+)\.", u)
            print("    ", datetime.fromtimestamp(int(k[1]), tw).strftime("%Y-%m-%d %H:%M") if k else "?", t[:60])
    for b in N.PTT_BOARDS:
        show(f"{b} 最新頁", f"{N.PTT_BASE}/bbs/{b}/index.html")
        for q in ("復華", *N._fh_codes()):
            show(f"{b} 搜尋 {q}", f"{N.PTT_BASE}/bbs/{b}/search?q={urllib.parse.quote(q)}")


def usgap() -> None:
    """2026-12-24 美股資料盤查：美元指數少一天的原因、那斯達克篩選器（市值）還連不連得上、市值的備援。只印不存。"""
    import time
    from datetime import datetime, timezone
    head("美元指數：Yahoo 最後幾根")
    for sym in ("DX-Y.NYB", "^VXN", "HYG", "SPY"):
        b = get(f"https://query1.finance.yahoo.com/v8/finance/chart/{sym}?period1={int(time.time()) - 12 * 86400}&period2={int(time.time())}&interval=1d", timeout=30)[1]
        try:
            r = json.loads(b)["chart"]["result"][0]
            m = r["meta"]
            reg = m["currentTradingPeriod"]["regular"]
            f = lambda t: datetime.fromtimestamp(t, timezone.utc).strftime("%m-%d %H:%M")   # noqa: E731
            print("   ", sym, m.get("exchangeTimezoneName"), "交易時段", f(reg["start"]), "~", f(reg["end"]), "現在", f(time.time()), "最新價", m.get("regularMarketPrice"), f(m.get("regularMarketTime") or 0))
            print("      ", [(f(t), c) for t, c in zip(r["timestamp"], r["indicators"]["quote"][0]["close"])][-7:], flush=True)
        except Exception as e:                                # noqa: BLE001
            print("   ", sym, type(e).__name__, b[:200])
    head("前一天收盤是空值時，range=1d 的 previousClose 給不給得到（^GSPC 12/22 官方 7,318.07）")
    for sym in ("^GSPC", "DX-Y.NYB", "SPY", "^VXN", "AAPL"):
        for q in ("range=1d&interval=1d", "range=5d&interval=1d", "range=1d&interval=1h"):
            b = get(f"https://query1.finance.yahoo.com/v8/finance/chart/{sym}?{q}", timeout=30)[1]
            try:
                r = json.loads(b)["chart"]["result"][0]
                m = r["meta"]
                print("   ", sym, q, "chartPreviousClose", m.get("chartPreviousClose"), "previousClose", m.get("previousClose"),
                      [x for x in r["indicators"]["quote"][0].get("close", [])][-3:], flush=True)
            except Exception as e:                            # noqa: BLE001
                print("   ", sym, q, type(e).__name__, b[:120])
    head("新寫法實跑：待收盤的前一個交易日、昨天空值用前收補")
    from arm.connectors import yahooq
    from arm.lab import heatfetch_us as HU
    from arm.clock import today_tw as tt
    print("   ", yahooq.fetch_foreign_on({"NVDA US", "AAPL US", "MU US", "8306 JP", "SAP GY", "ASML NA", "700 HK"}, os.environ.get("PDAY") or tt().isoformat()))
    for d in ("2026-12-22", "2026-12-23"):             # 12/22 的日線收盤整天是空值：那天與隔天都要有漲跌
        print("   ", d, yahooq.fetch_foreign_on({"NVDA US", "AAPL US", "MU US", "META US", "ANT US"}, d))
    got = {}
    HU._merge = HU._replace = lambda n, s_, new: got.__setitem__(n, sorted(new.items())[-4:]) or 0
    for n, sym, adj in (("us_dxy", "DX-Y.NYB", False), ("us_vxn", "^VXN", False), ("us_spy", "SPY", True)):
        HU.yahoo_us(n, sym, "2026-12-01", adj)
        print("   ", n, got.get(n))
    head("那斯達克篩選器（市值）")
    from arm.lab.fwdfetch import NASDAQ_HDR
    from arm.lab import ussxdata as UD
    for ex in ("NASDAQ", "NYSE"):
        t0 = time.time()
        st, b = get(UD.SCREEN_URL.format(ex=ex), timeout=45, headers=NASDAQ_HDR)
        print("   ", ex, st, f"{time.time() - t0:.0f}s", len(b), b[:120], flush=True)
    head("市值備援：Yahoo quote")
    from arm.lab import fwdfetch as F
    print("   fwdfetch 裡 Yahoo 的入口：", [x for x in dir(F) if "ahoo" in x or x == "Y"][:10], flush=True)


def prevclose() -> None:
    """任何一天的收盤是空值時，從隔天開始查的 chartPreviousClose 是不是就是那一天的收盤？拿有收盤的日子對答案。只印不存。"""
    import time
    from arm.clock import bar_day
    head("chartPreviousClose（從某一根的 1 小時前查起）對前一根的收盤")
    for sym in ("SPY", "HYG", "IEF", "DX-Y.NYB", "^VXN", "^GSPC", "^TWII", "TWD=X", "GC=F"):
        now = int(time.time())
        u = f"https://query1.finance.yahoo.com/v8/finance/chart/{sym}?period1={{}}&period2={{}}&interval=1d"
        try:
            r = json.loads(get(u.format(now - 16 * 86400, now), timeout=30)[1])["chart"]["result"][0]
            day, ts, cl = bar_day(r["meta"]), r["timestamp"], r["indicators"]["quote"][0]["close"]
            print("   ", sym, [(day(t).isoformat()[5:], None if c is None else round(c, 3)) for t, c in zip(ts, cl)][-6:])
            for k in range(max(1, len(ts) - 6), len(ts)):
                q = json.loads(get(u.format(ts[k] - 3600, now), timeout=30)[1])["chart"]["result"][0]
                print("       ", day(ts[k - 1]), "收盤", cl[k - 1], "｜查到", q["meta"].get("chartPreviousClose"), "第一根", day((q.get("timestamp") or [0])[0]), flush=True)
        except Exception as e:                                # noqa: BLE001
            print("   ", sym, type(e).__name__, str(e)[:120])


def futc() -> None:
    """油、金換月：Yahoo 有沒有單一合約（布蘭特 BZG27.NYM 這種代碼）、每天的收盤和連續合約 BZ=F／GC=F 差在哪。只印不存。"""
    from arm.clock import bar_day
    head("期貨單一合約對連續合約（最近 12 根日線）")
    for sym in ("BZ=F", "BZG27.NYM", "BZH27.NYM", "BZJ27.NYM", "CL=F", "CLG27.NYM", "CLH27.NYM", "GC=F", "GCZ26.CMX", "GCG27.CMX", "GCJ27.CMX"):
        try:
            r = json.loads(get(f"https://query1.finance.yahoo.com/v8/finance/chart/{sym}?range=1mo&interval=1d", timeout=30)[1])["chart"]["result"][0]
            m, day = r["meta"], bar_day(r["meta"])
            cl = r["indicators"]["quote"][0]["close"]
            print("   ", sym, m.get("shortName"), "｜現價", m.get("regularMarketPrice"), "前收", m.get("chartPreviousClose"), m.get("previousClose"),
                  [(day(t).isoformat()[5:], None if c is None else round(c, 2)) for t, c in zip(r["timestamp"], cl)][-12:], flush=True)
        except Exception as e:                                # noqa: BLE001
            print("   ", sym, type(e).__name__, str(e)[:120], flush=True)


def main(argv: list[str]) -> int:
    groups = argv or ["tw", "us"]
    if "nfci" in groups:
        nfci()
    if "nfcib" in groups:
        nfci_browser()
    if "nfciapi" in groups:
        nfci_api()
    if "h41" in groups:
        h41()
    if "nasdaq" in groups:
        nasdaq()
    if "blocked" in groups:
        blocked()
    if "usgap" in groups:
        usgap()
    if "futc" in groups:
        futc()
    if "prevclose" in groups:
        prevclose()
    if "small" in groups:
        small_check()
    if "h41c" in groups:
        h41_check()
    if "capred" in groups:
        capred()
    if "twcal" in groups:
        twcal()
    if "exright" in groups:
        exright()
    if "ptt" in groups:
        ptt()
    if "mopsrev" in groups:
        mopsrev()
    if "tw" in groups:
        tw()
    if "us" in groups:
        us()
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
