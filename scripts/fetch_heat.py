#!/usr/bin/env python3
"""景氣溫度頁的資料抓取（docs/lab_heat_plan.md 第 7、10 節）。只在 CI 跑：本容器的 proxy 擋這些站。

  每天（afterhours 每班、daily 06:35）：TZ=Asia/Taipei python3 scripts/fetch_heat.py
      日資料只抓最近一段；月資料每個來源一天成功抓一次（主計總處 15MB 的 XML 只在新月份該出來時才抓）；
      國發會燈號、外銷訂單、台美 CPI 照時程該出來了還沒有＝晚上的班次再抓（WATCH，行事曆官方自動補值當晚就拿得到）；
      官方分片有新的交易日才重算廣度。
  回補（`.ping/lab` 第一行寫 heatfill）：python3 scripts/fetch_heat.py --backfill --budget-min 45
      各來源從頭抓；期交所 P/C、證交所成交金額每月一請求，時間到就停、下一輪續補（已有整月的跳過）。
      只抓某幾個：第一行寫 heatfill:ndc,pmi（冒號後面＝--only，用回補清單的鍵名；ndc 會連出口一起抓）。
      第四版新來源（第 13.8 節）：mmf、spx、cbcbank、sitca、sfbflow 幾分鐘內抓完；qfii（證交所外資持股，每週一天）約 70 分鐘、分兩輪。

每個來源各自失敗、各自降級（抓不到保留既有的檔）；最後印每個檔的筆數與日期範圍。
"""
from __future__ import annotations

import argparse
import sys
import time
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from arm.lab import heat as H  # noqa: E402
from arm.lab import heatdata as HD  # noqa: E402
from arm.lab import heatfetch as F  # noqa: E402
from arm.lab import limits  # noqa: E402
from arm.lab import crashfetch as CF  # noqa: E402
from arm.clock import now_tw, today_tw  # noqa: E402

NAMES = ["margin", "inst", "futi", "opti", "mtxoi", "pcr", "vixtw", "taiex", "vix", "hyg", "ief", "turnover",
         "usdtwd", "money", "ndc", "ndc_first", "exports", "pmi", "orders", "twcpi", "effr", "fedtgt", "uscpi", "ust",
         "breadth", "mmf", "spx", "qfii", "cbcbank", "sitca", "sfbflow", "taiexm", "twcap", "twmgn", "mratio",
         "large", "sbl", "daytrade", "txoiv"]
# 月資料「新的一個月該出來了」的最早日子（第 m＋1 個月的第幾天）：只用來決定要不要抓，不影響驗證（驗證用 heatspec.RELEASE）
DUE = {"twcpi": (1, 5)}
# 公布日重抓（行事曆官方自動補值要當晚拿到，docs/macrocal_fill_plan.md 第二段）：{檔名: (下個月第幾天起, 台北幾點以後, 看第幾欄)}；
# 上個月的數字照時程該出來了而還沒有＝那幾天晚上的班次不受「一天成功一次」限制（heatdata.waiting）
LIMIT_S, TOTAL_S, HARD_S = 60, 380, 405      # 一個來源最多等幾秒、過了幾秒不再開新的、開了的最晚幾秒結束（步驟的 timeout 是 420；同 fetch_heat_us）
WATCH = {"ndc": (22, 16, 6), "orders": (18, 16, None), "twcpi": (5, 16, 1), "uscpi": (10, 21, None)}


def log(msg: str) -> None:
    print(msg, flush=True)


def run(name: str, fn, *a, limit: float | None = None, **kw) -> bool:
    return limits.run("heat", name, fn, *a, limit=limit, **kw)


def since(name: str, days: int, floor: str) -> str:
    d = HD.load(name)
    if not d:
        return floor
    return (date.fromisoformat(max(d)[:10]) - timedelta(days=days)).isoformat()


def due_month(name: str, today: date) -> bool:
    d = HD.load(name)
    if not d:
        return True
    rel = DUE[name]
    y, m = today.year, today.month
    for _ in range(3):                                        # 最近一個「應該已公布」的月份
        m -= 1
        if m == 0:
            y, m = y - 1, 12
        ym = f"{y:04d}-{m:02d}"
        if H.avail_date(ym, rel) <= today.isoformat():
            return max(d) < ym
    return False


def revised(key: str, day: str) -> bool:
    """證交所晚上會修正當天的三大法人（2026-12-23 投信 −77.2 → −95.1 億）：市場溫度計已經換成修正後的、這一份還是下午那次 → 這一班要重抓。"""
    from arm.lab import srccheck as SC
    fn = {"inst": SC.inst, "margin": SC.margin}.get(key)
    try:
        return bool(fn) and any(b[1] == day for b in fn()["bad"])
    except Exception as e:  # noqa: BLE001
        print(f"[heat] {key} 比對修正值失敗：{e}")
        return False


def daily() -> None:
    t0 = time.time()
    today = today_tw()
    st = HD.load("_state")
    late: list[str] = []

    now = now_tw()
    tw = today.isoformat()

    def one(name: str, fn, *a, limit: float = LIMIT_S) -> bool:
        gone = time.time() - t0
        if gone > TOTAL_S:
            late.append(name)
            return False
        return run(name, fn, *a, limit=min(limit, HARD_S - gone))

    def monthly(key: str, fn, *a, limit: float = LIMIT_S) -> None:   # 一天成功一次；在等新月份的晚上班次例外（WATCH）
        if st.get(key) == tw and not (key in WATCH and HD.waiting(key, now, *WATCH[key])):
            return
        if one(key, fn, *a, limit=limit) and st.get(key) != tw:
            st[key] = tw
            HD.save("_state", "fetch_heat", st)               # 抓好一個記一個：整支被砍也不會下一班全部重來

    def tw_run(name: str, key: str, fn, *a, limit: float = LIMIT_S) -> None:   # 台灣日資料：已有今天的就不再打來源站（一天好幾班）
        if (max(HD.load(key)) if HD.load(key) else "") >= tw and not revised(key, tw):
            return
        one(name, fn, *a, limit=limit)

    tw_run("融資", "margin", F.fm_margin, since("margin", 10, "2001-01-01"))
    tw_run("三大法人", "inst", F.fm_inst, since("inst", 10, "2004-01-01"))
    tw_run("期貨法人", "futi", F.fm_futi, since("futi", 10, "2018-01-01"))
    tw_run("選擇權法人", "opti", F.fm_opti, since("opti", 10, "2018-01-01"))
    tw_run("小台未平倉", "mtxoi", F.fm_mtxoi, since("mtxoi", 10, "2005-01-01"))
    first = date(today.year - (today.month == 1), (today.month - 2) % 12 + 1, 1)
    tw_run("P/C 比", "pcr", F.taifex_pcr, first)
    tw_run("台指 VIX", "vixtw", F.taifex_vix, 2)
    tw_run("加權指數", "taiex", F.yahoo, "taiex", "^TWII", since("taiex", 10, "1997-01-01"))
    one("美國 VIX", F.yahoo, "vix", "^VIX", since("vix", 10, "1990-01-01"))
    one("HYG", F.yahoo_adj, "hyg", "HYG", "2007-01-01")
    one("IEF", F.yahoo_adj, "ief", "IEF", "2002-01-01")
    tw_run("成交金額", "turnover", F.twse_turnover, first)
    tw_run("新台幣", "usdtwd", F.cbc_usdtwd)
    cal = sorted(HD.load("turnover"))
    qf = HD.load("qfii")
    tw_run("外資持股", "qfii", F.twse_qfiis, [d for d in cal[-15:] if d not in qf], 120, limit=135)
    # 面向指標盤查新來源（docs/lab_dims_plan.md）：大額交易人每月一請求；借券賣出、當沖逐日（最近 15 個交易日缺的）
    tw_run("大額交易人", "large", F.taifex_large, first, None, 120, limit=135)
    for key, name, fn in (("sbl", "借券賣出", F.twse_sbl), ("daytrade", "當沖", F.twse_daytrade)):
        have = HD.load(key)
        tw_run(name, key, fn, [d for d in cal[-15:] if d not in have], 120, limit=135)
    one("有效聯邦基金利率", F.nyfed_effr, since("effr", 15, F.NYFED_START))
    one("美國公債殖利率", F.treasury, today.year - (today.month == 1))
    one("S&P 500", F.yahoo, "spx", "^GSPC", since("spx", 10, "2010-01-01"))
    monthly("ndc", F.ndc)
    monthly("pmi", F.ndc_pmi)
    monthly("orders", F.moea_orders)
    monthly("money", F.cbc_money)
    monthly("uscpi", F.bls_cpi, today.year - 1)
    monthly("mmf", F.ofr_mmf)
    monthly("cbcbank", F.cbc_bank)
    monthly("twcap", CF.cbc_stock)                            # 大跌風險研究：上市總市值、融資（央行月資料，docs/lab_crash_plan.md）
    monthly("twmgn", CF.cbc_margin)
    monthly("sfbflow", F.sfb_flow)
    one("外資淨匯入（人工補）", F.sfb_manual)
    monthly("sitca", F.sitca_week, F.months_from(f"{first.year:04d}-{first.month:02d}"))
    if due_month("twcpi", today):
        monthly("twcpi", F.dgbas_cpi, limit=200)            # 15MB 的 XML
    one("廣度", F.breadth_update)
    from arm.lab import bubind as BD                            # 泡沫頁產業泡沫：台股產業指數（docs/lab_risk_plan.md 第 12 節）
    from arm.lab import icchain                                 # 細分族群名單（櫃買產業鏈平台；落檔超過 30 天才重抓，docs/lab_crash_plan.md 第 21.5 節）
    if icchain.stale(icchain.load()):
        if time.time() - t0 < HARD_S - 180:                   # 約 40 頁、實測 124 秒，全部抓完才寫檔：時間不夠就不開始
            one("產業鏈平台名單", icchain.fetch, limit=200)
        else:
            late.append("產業鏈平台名單")
    one("台股產業指數", BD.indtw_update)
    from arm.lab import mratio as MR                            # 大盤融資維持率（回補的逐檔合計＋之後的官方分片；大神策略第三段）
    one("融資維持率", MR.update_series)
    one("寬度與深度", F.bdepth_update, limit=240)                 # 訊號總覽第 4.15 節（sigspec VER 25；放最後：約 1 分鐘，逾時也只少這一項）
    if late:
        log(f"[heat] ⚠ 已經 {time.time() - t0:.0f} 秒，這一班沒抓：{'、'.join(late)}（下一班再抓）")


def _indtw(force: bool = False) -> int:
    from arm.lab import bubind as BD
    return BD.indtw_update(force)


def _twtr() -> int:
    from arm.lab import v3data
    return v3data.backfill_tr(2003, 2012)


def backfill(budget_min: float, only: set[str] | None) -> None:
    t_end = time.time() + budget_min * 60

    def want(k: str) -> bool:
        return not only or k in only

    jobs = [
        ("margin", "融資", F.fm_margin, ("2001-01-01",)),
        ("inst", "三大法人", F.fm_inst, ("2004-01-01",)),
        ("futi", "期貨法人", F.fm_futi, ("2018-01-01",)),
        ("opti", "選擇權法人", F.fm_opti, ("2018-01-01",)),
        ("mtxoi", "小台未平倉", F.fm_mtxoi, ("2005-01-01",)),
        ("taiex", "加權指數", F.yahoo, ("taiex", "^TWII", "1997-01-01")),
        ("vix", "美國 VIX", F.yahoo, ("vix", "^VIX", "1990-01-01")),
        ("hyg", "HYG", F.yahoo_adj, ("hyg", "HYG", "2007-01-01")),
        ("ief", "IEF", F.yahoo_adj, ("ief", "IEF", "2002-01-01")),
        ("usdtwd", "新台幣", F.cbc_usdtwd, ()),
        ("money", "M1B／M2", F.cbc_money, ()),
        ("ndc", "景氣指標", F.ndc, ()),
        ("pmi", "PMI", F.ndc_pmi, ()),
        ("orders", "外銷訂單", F.moea_orders, ()),
        ("twcpi", "台灣 CPI", F.dgbas_cpi, ()),
        ("uscpi", "美國 CPI", F.bls_cpi, (1985,)),
        ("ust", "美國公債殖利率", F.treasury, (1990,)),
        ("effr", "聯邦基金利率（H.15）", F.dbn_effr, ()),
        ("effr", "聯邦基金利率（紐約聯準銀行）", F.nyfed_effr, (F.NYFED_START,)),
        ("vixtw", "台指 VIX", F.taifex_vix, (4,)),
        ("breadth", "廣度", F.breadth_update, (True,)),
        ("bdepth", "寬度與深度（台股）", F.bdepth_update, (True,)),
        ("indtw", "台股產業指數", _indtw, (True,)),
        ("mmf", "美國貨幣基金", F.ofr_mmf, ()),
        ("spx", "S&P 500", F.yahoo, ("spx", "^GSPC", "2010-01-01")),
        ("cbcbank", "央行銀行資金", F.cbc_bank, ()),
        ("sitca", "投信持股比重", F.sitca_week, (F.months_from(F.SITCA_START),)),
        ("sfbflow", "外資淨匯入", F.sfb_flow, ()),
        ("twcap", "上市股票總市值（央行）", CF.cbc_stock, ()),           # 大跌風險研究（docs/lab_crash_plan.md）
        ("twmgn", "融資融券（央行）", CF.cbc_margin, ()),
        ("usvol", "美股指數成交量", CF.us_volume_all, ()),
        ("twtr", "加權報酬指數 2003～2012（期貨加碼研究）", _twtr, ()),   # docs/lab_tilt_plan.md 第 3 節
    ]
    for key, name, fn, a in jobs:
        if want(key):
            run(name, fn, *a)
    if want("pcr"):
        run("P/C 比", F.taifex_pcr, date(2002, 1, 1), None, max(60.0, min(900.0, t_end - time.time() - 60)))
    if want("turnover"):
        run("成交金額", F.twse_turnover, date(1999, 1, 1), None, max(60.0, t_end - time.time() - 60))
    if want("qfii"):                                          # 每週一天（2004 起）＋最近 15 天；每請求 3.5 秒，分兩輪
        days = F.qfii_days(sorted(HD.load("turnover")), HD.load("qfii"))
        run("外資持股", F.twse_qfiis, days, max(60.0, t_end - time.time() - 60))
    # 面向指標盤查新來源（docs/lab_dims_plan.md 第 1 段）：大額交易人每月一請求；借券賣出（2005-07 起）、當沖（2014 起）每週一天＋最近 15 天
    if want("large"):
        run("大額交易人", F.taifex_large, F.LARGE_START, None, max(60.0, t_end - time.time() - 60))
    for key, name, fn, start in (("sbl", "借券賣出", F.twse_sbl, F.SBL_START), ("daytrade", "當沖", F.twse_daytrade, F.DT_START)):
        if want(key):
            days = F.qfii_days(sorted(HD.load("turnover")), HD.load(key), start)
            log(f"[heat] {name}：要補 {len(days)} 天")
            run(name, fn, days, max(60.0, t_end - time.time() - 60))


def summary() -> None:
    for k in NAMES:
        d = HD.load(k)
        ks = sorted(d)
        log(f"[heat] 檔 {k:9s} {len(ks):6d} 筆  {ks[0] if ks else '—'} ～ {ks[-1] if ks else '—'}")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--backfill", action="store_true")
    ap.add_argument("--budget-min", type=float, default=45)
    ap.add_argument("--only", default="", help="只跑這些檔（逗號分隔，回補用）")
    a = ap.parse_args()
    t0 = time.time()
    if a.backfill:
        backfill(a.budget_min, {x for x in a.only.split(",") if x} or None)
    else:
        daily()
    summary()
    log(f"[heat] 完成，{time.time() - t0:.0f} 秒")


if __name__ == "__main__":
    main()
