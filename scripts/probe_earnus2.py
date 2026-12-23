"""美股財報季的資料探針 2（2026-12-24）：只印、不寫檔。只在 CI 跑。
  1. Yahoo 季資料的營收為什麼整批是空的：一起要、單獨要、換主機、換項目名稱
  2. 沒有營收年增的公司，證監會 companyfacts 最近一季有哪些營收、淨利項目
用法：python3 scripts/probe_earnus2.py [代號 ...]
"""
from __future__ import annotations

import json
import re
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

SYMS = sys.argv[1:] or ["MA", "AVAV", "BNY", "NEE", "NLY", "ARR", "LADR", "ESLT", "SPOT", "AVGO", "BE"]
TS = "https://{h}.finance.yahoo.com/ws/fundamentals-timeseries/v1/finance/timeseries/{s}?{extra}type={t}&period1={p1}&period2={p2}"


def ts(Y, sym: str) -> None:
    p2 = int(time.time())
    for h, extra, t, days in (("query2", "", "quarterlyTotalRevenue,quarterlyNetIncome", 800), ("query2", "", "quarterlyTotalRevenue", 800),
                              ("query1", f"symbol={sym}&", "quarterlyTotalRevenue", 800), ("query2", "", "quarterlyOperatingRevenue", 800),
                              ("query2", "", "quarterlyTotalRevenue", 3000),
                              ("query2", f"symbol={sym}&", "quarterlyTotalRevenue,quarterlyOperatingRevenue,quarterlyNetIncome,annualTotalRevenue", 800)):
        st, b = Y.get(TS.format(h=h, s=sym, extra=extra, t=t, p1=p2 - days * 86400, p2=p2))
        try:
            o = json.loads((b or b"{}").decode("utf-8"))
            for r in (o.get("timeseries") or {}).get("result") or []:
                k = (r.get("meta") or {}).get("type", ["?"])[0]
                pts = [(x.get("asOfDate"), (x.get("reportedValue") or {}).get("raw"), x.get("periodType"), x.get("currencyCode")) for x in r.get(k) or [] if x]
                print(f"  {h} {days}天 要 {t[:45]} → {k}: {len(pts)} 筆 {pts[-2:]}")
            if (o.get("timeseries") or {}).get("error"):
                print("   錯誤", o["timeseries"]["error"])
        except Exception as e:                                # noqa: BLE001
            print("  解析失敗", st, type(e).__name__, (b or b"")[:160])
        time.sleep(0.6)


def sec(sym: str, cik: int, email: str) -> None:
    from arm.lab import secfin as SF
    try:
        doc = SF.fetch_facts(cik, email)
    except Exception as e:                                    # noqa: BLE001
        print(f"  證監會 {sym} {cik} ✗ {type(e).__name__}: {str(e)[:80]}")
        return
    print(f"  證監會 {sym} cik {cik} {doc.get('entityName')} 分類 {list((doc.get('facts') or {}))}")
    pat = re.compile(r"Revenue|NetIncome|ProfitLoss|InterestIncome|InterestAndDividendIncomeOperating|InvestmentIncomeInterest", re.I)
    for tax, tags in (doc.get("facts") or {}).items():
        for tag, v in tags.items():
            if not pat.search(tag):
                continue
            for unit, rows in (v.get("units") or {}).items():
                q = [r for r in rows if r.get("start") and r.get("end", "") >= "2026-07-01"
                     and 75 <= (time.mktime(time.strptime(r["end"], "%Y-%m-%d")) - time.mktime(time.strptime(r["start"], "%Y-%m-%d"))) / 86400 <= 105]
                if q:
                    r = q[-1]
                    print(f"    {tax}:{tag} [{unit}] {r['start']}～{r['end']} {r['val']} {r.get('form')} {r.get('filed')}")


def main() -> None:
    from arm.lab import fcst
    from arm.lab import secfin as SF
    from arm.lab.ussxdata import ysym
    Y = fcst._Yahoo()
    print("Yahoo crumb", "有" if Y.login() else "沒有")
    email = SF.contact()
    tick = SF.fetch_tickers(email) if email else {}
    for i, s in enumerate(SYMS):
        print(f"\n== {s}")
        if i < 4:
            ts(Y, s)
        if email and tick.get(ysym(s)):
            sec(s, tick[ysym(s)], email)
        else:
            print("  證監會：查不到編號", bool(email))


if __name__ == "__main__":
    main()
