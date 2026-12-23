"""每份資料有沒有停住（2026-12-22）：來源網站壞掉時，抓取只在日誌印一行、沿用舊檔，沒有人會看到。

  check(now)          → 停住的 [[檔名, 白話名稱, 最後一筆], …]（valog 每天記、後台列出）
  push_line(cur, prev, last) → 06:35 推播一行：這天才停住的；每週最後一個交易日把還沒好的再列一次

當過例子的：失業救濟金停在 12/5（勞工部網站擋 CI）、公債殖利率停一個月（轉載站沒更新）、「今年美股」表停了八週（版本對不上）。
每一項「平常最多落後多少」是看 2026-10-05～12-22 每天 main 上實際的資料日定的，再留一點空檔；天數從那一期的最後一天算起
（月資料＝月底、季資料＝季底），日資料算交易日。新的資料檔沒登記在這裡，tests/test_datawatch.py 會紅。"""
from __future__ import annotations

import calendar
import re
from datetime import date, timedelta

from .. import clock
from . import heatdata as HD
from . import store

TD = 3                       # 日資料：昨天以前已經有這麼多個交易日沒進來＝停住
# 台灣的日資料（照證交所休市表算交易日）
TW = {"bdepth": "產業寬度", "breadth": "上漲家數", "daytrade": "當沖", "futi": "期貨法人", "inst": "三大法人", "large": "大額交易人",
      "margin": "融資", "mratio": "融資維持率", "mtxoi": "小台未平倉", "opti": "選擇權法人", "pcr": "P/C 比", "qfii": "外資持股",
      "sbl": "借券賣出", "turnover": "成交金額", "tw_lppls": "台股泡沫模型", "vixtw": "台指 VIX", "usdtwd": "新台幣", "taiex": "加權指數",
      "txoiv": "選擇權隱含波動"}
# 美國的日資料（照紐約證交所休市表）；結尾 * ＝同一類的好幾份
US = {"effr": "聯邦基金利率", "fedtgt": "聯準會目標利率", "hyg": "高收益債 ETF", "ief": "公債 ETF", "spx": "S&P 500", "ust": "美國公債殖利率",
      "vix": "VIX", "us_breadth": "美股漲跌家數", "us_dxy": "美元指數", "us_etf_*": "美股類股 ETF", "us_h15": "美國公債殖利率（聯準會）",
      "us_lev_*": "槓桿 ETF", "us_lppls_*": "美股泡沫模型", "us_px_*": "美股指數", "us_qqew": "那斯達克 100 等權", "us_qqq": "QQQ",
      "us_rsp": "S&P 500 等權", "us_spy": "SPY", "us_vix3m": "三個月 VIX", "us_vol_*": "美股成交量", "us_vxn": "那斯達克 VIX"}
# 週、月、季、年資料：那一期最後一天之後過了幾天還沒有下一期＝停住
DAYS = {"fwd_agg": ("分析師預估", 6), "ecb_dec": ("歐洲央行決議", 60), "sitca": ("投信基金週資料", 24), "us_aaii": ("散戶情緒調查", 15),
        "us_ads": ("美國經濟即時指數", 17), "us_cftc_am*": ("美股期貨部位", 17), "us_cftc_mini*": ("美股期貨部位", 17),
        "us_cftc_vix": ("VIX 期貨部位", 17), "us_claims": ("美國失業救濟金", 21), "us_h41": ("聯準會資產負債表", 12),
        "us_nfci": ("金融情勢指數", 16),
        "cbcbank": ("央行銀行資料", 68), "exports": ("台灣出口", 68), "mmf": ("美國貨幣基金", 60), "money": ("台灣貨幣供給", 68),
        "ndc": ("景氣對策信號", 68), "ndc_first": ("景氣對策信號（首次公布）", 68), "orders": ("外銷訂單", 62), "pmi": ("台灣 PMI", 42),
        "sfbflow": ("外資淨匯入", 45), "taiexm": ("加權指數月均", 68), "twcap": ("上市總市值", 68), "twmgn": ("融資月資料", 68),
        "twcpi": ("台灣物價", 52), "twgdp": ("台灣 GDP", 160), "twgdp_yoy": ("台灣 GDP 年增率", 160), "us_bls": ("美國就業與物價", 46),
        "us_payems": ("美國非農就業", 46), "uscpi": ("美國 CPI", 50), "us_cli": ("OECD 領先指標", 50), "us_cp": ("美國企業獲利", 190),
        "us_ebp": ("信用利差", 55), "us_ff49*": ("美股產業報酬", 80), "us_gdp": ("美國 GDP", 135), "us_m2": ("美國 M2", 70),
        "us_philly": ("費城聯準銀行製造業", 30), "us_shiller": ("Shiller 本益比", 45), "us_spf": ("專業預測者調查", 60),
        "us_tech_q": ("美國科技業獲利", 195), "us_tech_a": ("美國科技業獲利（年）", 640), "us_umich": ("密大消費者信心", 35),
        "us_wsts": ("全球半導體銷售", 82), "us_z1": ("美國資金流量表", 180)}
# data/lab 底下另外幾份：檔名 → (名稱, 取最後一筆的欄位, 幾天；"td5"＝台股、美股都過了 5 個交易日，農曆年連假才不會誤報)
# （earn_us_raw、ks_live 的 made 每次建頁都會重寫，抓不到也一樣，所以看裡面資料自己的日期）
OTHER = {"ytd_us.json": ("今年美股表", lambda d: d.get("data_last"), 14), "ussx_fin.json": ("美股個股季報", lambda d: d.get("made"), 13),
         "earn_us_raw.json": ("美股財報季資料", lambda d: _mid(x.get("at") for x in (d.get("s") or {}).values()), 8),
         "ks_live.json": ("策略熔斷", lambda d: min((max(x["d"]) for x in (d.get("ser") or {}).values() if x.get("d")), default=None), "td5"),
         "unitchg.json": ("減資與面額變更表", lambda d: min((str(v)[:10] for v in (d.get("at") or {}).values()), default=None), 5),
         "stkdiv.json": ("上市配股明細", lambda d: _stk_gap(d.get("rows") or []), 7),
         "twii.json": ("加權指數開盤", lambda d: max(d.get("q") or {}, default=None), "td5"),
         "v3_tr.json": ("加權報酬指數", lambda d: max(d.get("q") or {}, default=None), "td5"),
         "sxlive.json": ("新飆股前瞻記錄", lambda d: d.get("last"), 13)}
# 一天、一週、一月一檔的：最後一檔的日期
DIRS = {"tdcc": ("集保股權分散表", lambda: max(store.dates("tdcc"), default=None), 13), "indtw": ("台股產業指數", lambda: _indtw(), "td5"),
        "fcst_y": ("台股個股分析師預估", lambda: max(store.dates("fcst_y"), default=None), 13)}
# 一個檔裡好幾個市場各抓各的：分開看
SPLIT = {"fwd_agg": {"tw": "台股分析師預估", "spx": "美股分析師預估"}}
# 不會再更新的歷史段、名單與設定（沒有「最後一天」可看）
SKIP = {"taiex90", "us_cftc_big", "us_cftc_big_nq", "breadth_check", "calcons", "ins_members", "ins_state", "psy_cv", "psy_cv_drift",
        "reldates", "us_bls_cal", "_state", "_state_us"}


def _mid(xs) -> str | None:
    """中間那一筆：一兩家抓不到不算停住，一半以上停住才算。"""
    xs = sorted(x for x in xs if x)
    return xs[len(xs) // 2] if xs else None


def _indtw() -> str | None:
    from . import bubind
    return bubind.indtw_last() or None


def _stk_gap(rows: list) -> str:
    """最早一筆還沒有明細的除權日；都有＝今天（沒有停住）。"""
    from . import collect
    return min((d for d, _ in collect.stkdiv_want(rows)), default=clock.today_tw().isoformat())


def rule(name: str) -> tuple[str, str, int] | None:
    """→ (名稱, "tw"／"us"／"days", 上限)；沒登記＝None。"""
    for kind, T in (("tw", TW), ("us", US), ("days", DAYS)):
        for k, v in T.items():
            if name == k or (k.endswith("*") and name.startswith(k[:-1])):
                return (v[0], kind, v[1]) if kind == "days" else (v, kind, TD)
    return None


def period_end(k: str) -> date | None:
    """資料的鍵 → 那一期的最後一天。"""
    k = str(k)
    m = re.match(r"^(\d{4})-?Q([1-4])$", k)
    if m:
        k = f"{m[1]}-{int(m[2]) * 3:02d}"
    try:
        if re.match(r"^\d{4}$", k):
            return date(int(k), 12, 31)
        if re.match(r"^\d{4}-\d{2}$", k):
            y, mo = int(k[:4]), int(k[5:7])
            return date(y, mo, calendar.monthrange(y, mo)[1])
        return date.fromisoformat(k[:10])
    except ValueError:
        return None


def missed(last: date, today: date, kind: str, cap: int = TD) -> int:
    """last 之後、昨天以前有幾個交易日（到 cap 就不再數）。休市表讀不到的日子當平日。"""
    from .. import twholidays, usnews
    n, d = 0, last + timedelta(days=1)
    while d < today and n < cap:
        shut = d.weekday() >= 5 or (d in usnews._US_MKT_HOLIDAYS if kind == "us" else twholidays.is_closed(d))
        n += not shut
        d += timedelta(days=1)
    return n


def is_late(name: str, last: str, today: date) -> bool:
    r, e = rule(name), period_end(last)
    if not r or e is None:
        return False
    return (today - e).days > r[2] if r[1] == "days" else missed(e, today, r[1]) >= r[2]


def check(now) -> list[list[str]]:
    today = now.date()
    out = []
    for p in sorted((store.LAB / HD.KIND).glob("*.json.gz")):
        name = p.name[:-len(".json.gz")]
        if name in SKIP:
            continue
        d = HD.load(name)
        ks = [k for k, v in d.items() if v is not None and period_end(k)] if isinstance(d, dict) else []
        for part, nm in (SPLIT.get(name) or {None: None}).items():
            xs = [k for k in ks if part is None or (d[k] or {}).get(part)]
            if ks and is_late(name, max(xs, default="1900-01-01"), today):
                out.append([name if part is None else f"{name}:{part}", nm or rule(name)[0], max(xs, default="—")])
    from . import collect                                       # 月營收：過了公告期限還沒到齊（新飆股、月營收驚喜的名單要用）
    want = collect._rev_want(today)
    if want and not collect.rev_full(want):
        out.append(["rev", f"{int(want[5:7])} 月營收", (store.dates("rev") or ["—"])[-1]])
    for f, nm, v, lim in [(f, nm, get(store.read_json(f, {}) or {}), lim) for f, (nm, get, lim) in OTHER.items()] + \
                         [(k, nm, get(), lim) for k, (nm, get, lim) in DIRS.items()]:
        e = period_end(v) if v else None
        if e is None or (min(missed(e, today, k, 5) for k in ("tw", "us")) >= 5 if lim == "td5" else (today - e).days > lim):
            out.append([f, nm, str(v or "—")[:10]])
    return out


def _d(k: str) -> str:
    return f"{int(k[5:7])}/{int(k[8:10])}" if re.match(r"^\d{4}-\d{2}-\d{2}", k) else (f"{int(k[5:7])} 月" if re.match(r"^\d{4}-\d{2}$", k) else k)


def push_line(cur: list | None, prev: list | None, last: str) -> str | None:
    """這天才停住的；一週最後一個交易日把還沒好的全部再列一次。同名的（好幾份）只寫一次。"""
    if not cur:
        return None
    old = {x[0] for x in prev or []}
    from .strategy import trading_days_after
    d = date.fromisoformat(last)                                # 下一個交易日已經是下一週＝這一天是這週最後一個交易日（12/24、12/31 都是週四）
    xs = cur if date.fromisoformat(trading_days_after(last, 1)[0]).isocalendar()[:2] != d.isocalendar()[:2] else [x for x in cur if x[0] not in old]
    seen = list(dict.fromkeys(f"{x[1]}（停在 {_d(x[2])}）" for x in xs))
    return ("資料停住：" + "、".join(seen[:4]) + (f" 等 {len(seen)} 項" if len(seen) > 4 else "") + "，來源可能壞了，要修。") if seen else None
