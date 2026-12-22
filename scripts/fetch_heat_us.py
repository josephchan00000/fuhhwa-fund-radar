#!/usr/bin/env python3
"""景氣溫度・美股版與台股泡沫面向的資料抓取（docs/lab_heat_us_plan.md 第 14、15 節）。只在 CI 跑：本容器的 proxy 擋這些站。

  每天（afterhours 每班、daily 06:35）：TZ=Asia/Taipei python3 scripts/fetch_heat_us.py
      指數與日資料：資料已經到最近一個收盤的美股交易日就不再打 Yahoo；
      週資料、月資料、季資料：每個來源一天成功抓一次（_state_us 記日期；勞工統計局失業率／CPI 照時程該出來了還沒有＝晚上的班次再抓）；台灣季 GDP 只在新的一季該出來時才抓；
      LPPLS：有新的一週才算（要 numpy；沒裝就跳過、印原因）。
  回補（`.ping/lab` 第一行寫 usfill）：python3 scripts/fetch_heat_us.py --backfill
      全部來源從頭抓（Yahoo、DBnomics、CFTC、BLS 1947 起分 8 次、Shiller、WSTS…）；
      加權指數 1990～1998（證交所 FMTQIK 每月一請求，約 6 分鐘）。

每個來源各自失敗、各自降級（抓不到保留既有的檔）；最後印每個檔的筆數與日期範圍。
一個網站壞掉不拖垮其他（2026-12-17～22 那斯達克網站一直逾時，用完整支的 420 秒，漲跌家數、聯準會、申領失業救濟金停了五天）：
  每個來源最多等 LIMIT_S 秒（時間到就放棄那一個）；最慢的兩個（內部人、成分股預估）排最後；抓好一個記一個（_state_us），
  整支被砍也不會下一班全部重來；超過 TOTAL_S 就不再開新的。
"""
from __future__ import annotations

import argparse
import signal
import sys
import time
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from arm.lab import heat as H  # noqa: E402
from arm.lab import heatdata as HD  # noqa: E402
from arm.lab import heatfetch_us as U  # noqa: E402
from arm.lab import bubindfetch as BF  # noqa: E402
from arm.clock import now_tw, today_tw  # noqa: E402

NAMES = ["us_px_spx", "us_px_ixic", "us_px_ndx", "us_px_sox", "us_vxn", "us_vix3m", "us_dxy", "us_rsp", "us_spy", "us_qqq", "us_qqew",
         "us_h15", "us_h41", "us_m2", "us_z1", "us_gdp", "us_cp", "us_spf", "us_tech_q", "us_tech_a", "fwd_agg",
         "us_cftc_am", "us_cftc_vix", "us_cftc_big", "us_cftc_mini", "us_cftc_am_nq", "us_cftc_big_nq", "us_cftc_mini_nq",
         "us_philly", "us_ads", "us_cli", "us_claims", "us_bls", "us_umich", "us_ebp", "us_shiller", "us_wsts",
         "taiex90", "twgdp"] + [f"us_lppls_{k}" for k in U.US_INDEX_SYM] + ["tw_lppls"] \
    + ["us_ff49x", "us_ff49n", "us_ff49s"] + [f"us_etf_{s}" for s in BF.etf_names()] \
    + [f"us_vol_{k}" for k in U.US_INDEX_SYM] + ["us_breadth"] + [f"us_lev_{s}" for s in U.lev_names()] \
    + ["ins_members", "ins_state", "us_payems", "us_nfci", "us_aaii"]
YAHOO = [("us_px_spx", "^GSPC", "1927-01-01"), ("us_px_ixic", "^IXIC", "1971-01-01"),
         ("us_px_ndx", "^NDX", "1985-01-01"), ("us_px_sox", "^SOX", "1994-01-01"),
         ("us_vxn", "^VXN", "2001-01-01"), ("us_vix3m", "^VIX3M", "2006-01-01"), ("us_dxy", "DX-Y.NYB", "1971-01-01")]
ADJ = [("us_rsp", "RSP", "2003-01-01"), ("us_spy", "SPY", "1993-01-01"),
       ("us_qqq", "QQQ", "1999-03-01"), ("us_qqew", "QQEW", "2006-04-01")]   # 後兩檔：寬度與深度的大型股撐盤（breadthspec）


LIMIT_S = 60                         # 每天那一班：一個來源最多等這麼久（正常 0～3 秒）
TOTAL_S = 380                        # 每天那一班：過了這麼久就不再開新的來源（workflow 的 timeout 是 420 秒）
HARD_S = 405                         # 開了的也要在這之前結束（留時間寫檔）


class TooLong(BaseException):
    """一個來源等太久。用 BaseException：抓取程式裡的 except Exception 不會把它吃掉、繼續等下一個請求。"""


def _alarm(*_):
    raise TooLong


def log(msg: str) -> None:
    print(msg, flush=True)


def run(name: str, fn, *a, limit: float | None = None, **kw) -> bool:
    """跑一個來源；limit＝最多等幾秒（None＝不限，回補用）。"""
    t0 = time.time()
    old = signal.signal(signal.SIGALRM, _alarm) if limit else None
    try:
        if limit:
            signal.setitimer(signal.ITIMER_REAL, limit, 10)    # 之後每 10 秒再叫一次：第一次可能剛好在等平行請求收尾
        n = fn(*a, **kw)
        log(f"[heat-us] {name}: {n} 筆新增或改動（{time.time() - t0:.0f}s）")
        return True
    except TooLong:
        log(f"[heat-us] {name} ✗ 超過 {limit:.0f} 秒，放棄這一個、其他照抓")
        return False
    except Exception as e:                                    # noqa: BLE001 —— 每個來源各自失敗
        log(f"[heat-us] {name} ✗ {type(e).__name__}: {str(e)[:200]}（{time.time() - t0:.0f}s）")
        return False
    finally:
        if limit:
            signal.setitimer(signal.ITIMER_REAL, 0)
            signal.signal(signal.SIGALRM, old)


def lppls_update() -> None:
    """LPPLS 每週一次：有新的週末交易日才算（要 numpy）。整段歷史在研究時算好入庫（scripts/run_heat_us.py），
    這裡只補新的週；檔案還沒有的話跳過（整段在 CI 算要一個多小時）。"""
    try:
        from arm.lab import heatbubble as B
    except Exception as e:                                    # noqa: BLE001
        log(f"[heat-us] LPPLS 跳過：{type(e).__name__} {str(e)[:120]}")
        return
    for idx in U.US_INDEX_SYM:
        run(f"LPPLS {idx}", B.lppls_update, f"us_lppls_{idx}", HD.load(f"us_px_{idx}"))
    run("LPPLS 加權指數", B.lppls_update, "tw_lppls", B.taiex_daily())


def daily() -> None:
    t0 = time.time()
    today = today_tw().isoformat()
    st = HD.load("_state_us")
    late: list[str] = []

    def one(key: str, fn, *a, limit: float = LIMIT_S) -> bool:
        gone = time.time() - t0
        if gone > TOTAL_S:
            late.append(key)
            return False
        return run(key, fn, *a, limit=min(limit, HARD_S - gone))

    def once(key: str, fn, *a, force: bool = False, limit: float = LIMIT_S) -> None:  # 一天成功一次（force＝在等新月份的晚上班次）
        if st.get(key) == today and not force:
            return
        if one(key, fn, *a, limit=limit) and st.get(key) != today:
            st[key] = today
            HD.save("_state_us", "fetch_heat_us", st)          # 抓好一個記一個

    last = U.latest_us_close_day()
    for name, sym, start in YAHOO:
        have = HD.load(name)
        if have and max(have) >= last:
            continue
        a = start if not have else max(start, (date.fromisoformat(max(have)) - timedelta(days=10)).isoformat())
        one(name, U.yahoo_us, name, sym, a)
    for name, sym, start in ADJ:
        once(name, U.yahoo_us, name, sym, start, True)
    from arm.lab import crashfetch as CF                     # 大跌風險研究：指數成交量（docs/lab_crash_plan.md）
    for k, (sym, start) in CF.US_VOL.items():
        name = f"us_vol_{k}"
        have = HD.load(name)
        if have and max(have) >= last:
            continue
        a = start if not have else max(start, (date.fromisoformat(max(have)) - timedelta(days=10)).isoformat())
        one(name, CF.yahoo_volume, name, sym, a)
    for sym in BF.etf_names():                               # 產業泡沫：類股 ETF 與 SPY 收盤（docs/lab_risk_plan.md 第 12 節）
        name = f"us_etf_{sym}"
        have = HD.load(name)
        if have and max(have) >= last:
            continue
        a = BF.BI.US_START if not have else (date.fromisoformat(max(have)) - timedelta(days=10)).isoformat()
        one(name, U.yahoo_us, name, sym, a)
    for sym in U.lev_names():                                # 槓桿 ETF 成交金額（heatspec_us VER 3 的 S6）
        name = f"us_lev_{sym}"
        have = HD.load(name)
        if have and max(have) >= last:
            continue
        a = U.LEV_START if not have else (date.fromisoformat(max(have)) - timedelta(days=10)).isoformat()
        one(name, U.yahoo_dv, name, sym, a)
    once("us_ff49", BF.ff49)
    once("us_h15", U.h15)
    one("us_h15_ust", U.h15_ust)                             # 轉載站沒有的日子用財政部的補：每一班都做（不連網）
    once("us_h41", U.h41)
    if U.h41_due(HD.load("us_h41"), today):                  # 該公布了還沒有：每一班去看官方網頁，補到為止
        one("us_h41_fed", U.h41_fed)
    for name in U.CFTC_JOBS:
        have = HD.load(name)
        once(name, U.cftc, name, (max(have) if have else "1986-01-01")[:4] + "-01-01")
    for key, fn in (("us_philly", U.philly), ("us_ads", U.ads), ("us_cli", U.oecd_cli), ("us_claims", U.claims),
                    ("us_umich", U.umich), ("us_ebp", U.ebp), ("us_m2", U.m2), ("us_z1", U.z1), ("us_gdp", U.gdp), ("us_cp", U.cp),
                    ("us_shiller", U.shiller), ("us_wsts", U.wsts), ("us_nfci", U.nfci), ("us_aaii", U.aaii)):
        once(key, fn)
    if U.claims_due(HD.load("us_claims"), today):            # 勞工部網站擋 CI：改用 FRED 正式介面補（要金鑰）
        one("us_claims_fred", U.claims_fred)
    # 公布日重抓（行事曆官方自動補值，docs/macrocal_fill_plan.md 第二段）：失業率每月第一個週五、CPI 10～15 日，
    # 都是台北 20:30／21:30 公布——上個月的還沒有就讓 21 點以後的班次再抓（heatdata.waiting）
    now = now_tw()
    once("us_bls", U.bls, today_tw().year - 1,
         force=HD.waiting("us_bls", now, 1, 21, 0) or HD.waiting("us_bls", now, 10, 21, 1))
    from arm.lab import fwdfetch as F                        # 泡沫頁 VER 4 的未來獲利（docs/lab_risk_plan.md 第 11 節）
    once("us_spf", F.spf)                                    # 專業預測者調查、科技業獲利：一天一次
    once("us_tech", F.tech)
    one("fwd_tw", F.update_tw_agg)                           # 台股預估加總：每一班都算（不連網、內容沒變不改檔）
    from arm.lab import usbreadth as UB                      # 美股漲跌家數（S&P 500 成分股；大神策略第三段）
    if HD.load(UB.NAME):
        one("us_breadth", UB.daily)
        if UB.missing_days(HD.load("us_px_spx"), HD.load(UB.NAME)):
            once("us_breadth_gap", UB.fill_gaps, limit=150)   # 漏掉的日子一天補一次（日線，自己有 100 秒上限）
    g = HD.load("twgdp")
    if not g or H.avail_date(next_quarter(max(g)), (1, 28)) <= today:
        once("twgdp", U.twgdp)
    lppls_update()
    # 最慢的兩個排最後：都要跟很多個網址要資料，而且都會先問那斯達克網站要成分股
    from arm.lab import insider as INS                       # 成分股內部人買賣（S7）：一天一次、要 SEC_CONTACT_EMAIL
    left = lambda most: max(20.0, min(most, TOTAL_S - (time.time() - t0)))  # noqa: E731 —— 剩多少時間就抓多少，抓到的才來得及存
    once("ins", lambda: INS.run(left(150.0)), limit=200)
    once("fwd_us", lambda: F.update_us(budget_s=left(240.0)), limit=300)   # 美股成分股預估：一天一次（沒抓完下一輪續抓）
    if late:
        log(f"[heat-us] ⚠ 已經 {time.time() - t0:.0f} 秒，這一班沒抓：{'、'.join(late)}（下一班再抓）")


def next_quarter(ym: str) -> str:
    y, m = int(ym[:4]), int(ym[5:7]) + 3
    if m > 12:
        y, m = y + 1, m - 12
    return f"{y:04d}-{m:02d}"


def backfill(only: set | None = None) -> None:
    if only:                                                  # --only：只回補這幾個（例：us_cp）
        jobs = {"us_cp": U.cp, "us_z1": U.z1, "us_gdp": U.gdp, "us_wsts": U.wsts, "us_shiller": U.shiller,
                "us_nfci": U.nfci, "us_aaii": U.aaii, "us_payems": lambda: U.bls(1947)}   # 後三個：面向指標盤查（docs/lab_dims_plan.md）
        if only & {"us_spf", "us_tech", "fwd_us", "fwd_tw"}:              # 泡沫頁 VER 4 的未來獲利
            from arm.lab import fwdfetch as F
            jobs.update({"us_spf": F.spf, "us_tech": F.tech, "fwd_us": lambda: F.update_us(budget_s=900),
                         "fwd_tw": F.update_tw_agg})
        jobs.update({"ind_ff": BF.ff49, "ind_etf": BF.etf})            # 產業泡沫
        jobs["ewetf"] = lambda: sum(U.yahoo_us(n, s, a, True) for n, s, a in ADJ)   # 含息還原 ETF（RSP、SPY、QQQ、QQEW）
        if "cftc_nq" in only:                                  # 美股各指數籌碼（heatspec_us VER 3）：那斯達克 100 期貨
            for name in ("us_cftc_am_nq", "us_cftc_big_nq", "us_cftc_mini_nq"):
                run(name, U.cftc, name)
        if "lev" in only:                                      # 槓桿 ETF 成交金額
            for sym in U.lev_names():
                run(f"us_lev_{sym}", U.yahoo_dv, f"us_lev_{sym}", sym)
                time.sleep(2)
        if "ins" in only:                                      # 成分股內部人：季資料集＋每日索引（有時間上限，下次續做）
            from arm.lab import insider as INS
            run("ins", INS.run, 2900.0, True)
        if "usbreadth" in only:                               # 美股漲跌家數（大神策略第三段）：1996 起整段重算
            from arm.lab import usbreadth as UB
            jobs["usbreadth"] = UB.backfill
        if "gics" in only:
            from arm.lab import fwdfetch as F
            jobs["gics"] = F.update_gics
        if "cp_probe" in only:
            U.probe_cp()
        if "fwd_probe" in only:                               # 泡沫頁 VER 4 未來獲利的來源探針
            from arm.lab import fwdfetch as F
            F.probe()
        if "fwd_probe2" in only:
            from arm.lab import fwdfetch as F
            F.probe2()
        if "fwd_probe3" in only:
            from arm.lab import fwdfetch as F
            F.probe3()
        for k in sorted(only & set(jobs)):
            run(k, jobs[k])
        return
    for name, sym, start in YAHOO:
        run(name, U.yahoo_us, name, sym, start)
    for name, sym, start in ADJ:
        run(name, U.yahoo_us, name, sym, start, True)
    run("us_h15", U.h15)
    run("us_h15_ust", U.h15_ust)
    run("us_h41", U.h41)
    run("us_m2", U.m2)
    run("us_z1", U.z1)
    run("us_gdp", U.gdp)
    run("us_cp", U.cp)
    for name in U.CFTC_JOBS:
        run(name, U.cftc, name)
    for key, fn in (("us_philly", U.philly), ("us_ads", U.ads), ("us_cli", U.oecd_cli), ("us_claims", U.claims),
                    ("us_umich", U.umich), ("us_ebp", U.ebp), ("us_shiller", U.shiller), ("us_wsts", U.wsts),
                    ("twgdp", U.twgdp), ("us_nfci", U.nfci), ("us_aaii", U.aaii)):
        run(key, fn)
    run("us_bls", U.bls, 1947)
    run("taiex90", U.taiex90)
    from arm.lab import fwdfetch as F
    run("us_spf", F.spf)
    run("us_tech", F.tech)
    run("fwd_us", F.update_us, budget_s=900)
    run("fwd_tw", F.update_tw_agg)
    run("ind_ff", BF.ff49)
    run("ind_etf", BF.etf)


def summary() -> None:
    for k in NAMES:
        d = HD.load(k)
        ks = sorted(d)
        log(f"[heat-us] 檔 {k:14s} {len(ks):6d} 筆  {ks[0] if ks else '—'} ～ {ks[-1] if ks else '—'}")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--backfill", action="store_true")
    ap.add_argument("--only", default="", help="回補只跑這幾個（逗號分隔，例：us_cp,cp_probe）")
    a = ap.parse_args()
    t0 = time.time()
    if a.backfill:
        backfill({x.strip() for x in a.only.split(",") if x.strip()} or None)
    else:
        daily()
    summary()
    log(f"[heat-us] 完成，{time.time() - t0:.0f} 秒")


if __name__ == "__main__":
    main()
