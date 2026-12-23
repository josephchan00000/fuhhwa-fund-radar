"""Yahoo 日線：剛收盤那一天的收盤常常是空值（價格其實在 meta 裡），補回去。

2026-12-24 CI 探針：SPY、HYG、^VXN、美元指數的 12/22 那根全部是空值，直到隔天開盤都沒有補——只看日線的程式會少一天，
每次整段換掉的還會從 12/22 退回 12/21（美股強勢品質股的「跌破 50 日線」檢查因此慢一天，隔天開盤該賣的提醒會漏掉）。
`meta.regularMarketPrice` 是正規時段的最後成交價＝收盤價（盤後交易另有欄位），`regularMarketTime` 是那一筆的時間。
ETF 持股明細的 yahooq.close_on 早就這樣補（2026-10-21），這支給其他讀 Yahoo 日線的程式共用。
"""
from __future__ import annotations

import json
import time
import urllib.parse
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from .clock import bar_day

MARGIN_S = 900          # 收盤後再等 15 分鐘（收盤競價的價格才定案）


def _num(x) -> bool:
    return isinstance(x, (int, float)) and not isinstance(x, bool) and x == x


def _same_clock(meta: dict, t, d) -> int:
    """d 那天、和 t 同一個當地鐘點的時間戳（跨夏令、冬令時間不能只加 86400 秒：紐約 00:00 起算的商品會掉到前一天）。"""
    try:
        tz = ZoneInfo(meta["exchangeTimezoneName"])
    except (KeyError, TypeError, ValueError, OSError):
        tz = timezone(timedelta(seconds=int(meta.get("gmtoffset") or 0)))
    x = datetime.fromtimestamp(int(t), tz)
    return int(datetime(d.year, d.month, d.day, x.hour, x.minute, x.second, tzinfo=tz).timestamp())


def _shut(meta: dict, d) -> bool:
    """美國的交易所、那一天休市。"""
    from .usnews import _US_MKT_HOLIDAYS
    return meta.get("exchangeTimezoneName") == "America/New_York" and d in _US_MKT_HOLIDAYS


def hole(res: dict | None, now: float) -> int | None:
    """正在交易、而前一個交易日那根的收盤是空值 → 那一根是第幾根；沒有洞＝None。這時候 meta 已經換成今天的價格，fill_last 補不到。"""
    meta = (res or {}).get("meta") or {}
    day = bar_day(meta)
    reg = (meta.get("currentTradingPeriod") or {}).get("regular") or {}
    if not (reg.get("start") and reg.get("end") and reg["start"] <= now < reg["end"] + MARGIN_S):
        return None
    live = day(reg["start"])
    cl = ((((res.get("indicators") or {}).get("quote") or [{}])[0]) or {}).get("close") or []
    ix = [i for i, t in enumerate((res.get("timestamp") or [])[:len(cl)]) if t is not None and day(t) < live and day(t).weekday() < 5]
    return ix[-1] if ix and cl[ix[-1]] is None and not _shut(meta, day(res["timestamp"][ix[-1]])) else None


def fill_prev(res: dict | None, sym: str, now: float, get) -> tuple[str, float] | None:
    """hole 那一根用前收補（range=1d 的 chartPreviousClose；回來的那一根要是正在交易的這一天才算數）→ (日期, 收盤)；沒有洞、拿不到＝None。
    get(網址) → bytes。還原收盤照前一根的「還原÷收盤」換算（今天除息的已經算在裡面），那一天自己除息的再除回去。"""
    i = hole(res, now)
    if i is None:
        return None
    r1 = (((json.loads(get(f"https://query1.finance.yahoo.com/v8/finance/chart/{urllib.parse.quote(sym)}?range=1d&interval=1d").decode("utf-8"))
            .get("chart") or {}).get("result")) or [None])[0] or {}
    m1, t1 = r1.get("meta") or {}, r1.get("timestamp") or []
    d1, v = bar_day(m1), m1.get("chartPreviousClose")
    st = ((m1.get("currentTradingPeriod") or {}).get("regular") or {}).get("start")
    if not (_num(v) and v > 0 and t1 and st and d1(t1[0]) == d1(st) and st <= now):
        return None
    cl = res["indicators"]["quote"][0]["close"]
    day = bar_day(res["meta"])
    d = day(res["timestamp"][i])
    cl[i] = float(v)
    aj = ((((res.get("indicators") or {}).get("adjclose") or [{}])[0]) or {}).get("adjclose")
    if isinstance(aj, list) and i < len(aj) and aj[i] is None:
        j = next((k for k in range(i - 1, -1, -1) if _num(cl[k]) and _num(aj[k]) and cl[k] > 0), None)
        f = aj[j] / cl[j] if j is not None else 1.0
        for x in ((res.get("events") or {}).get("dividends") or {}).values():
            if j is not None and _num(x.get("date")) and _num(x.get("amount")) and day(x["date"]) == d and 0 < x["amount"] < cl[j]:
                f /= 1 - x["amount"] / cl[j]
        aj[i] = float(v) * f
    return d.isoformat(), float(v)


def fill_last(res: dict | None, now: float | None = None) -> dict | None:
    """chart API 的 result[0]：最後成交那一天已經收盤、那根日線的收盤卻是空值（或整根沒有）→ 用 meta 的收盤補上，直接改 res 並回傳。
    還在交易的那一天不補；日線本來就有收盤的不動。高低量也是空值就一起補，開盤沒有來源、留空。"""
    if not res:
        return res
    meta = res.get("meta") or {}
    px, at = meta.get("regularMarketPrice"), meta.get("regularMarketTime")
    ts = res.get("timestamp")
    q = (((res.get("indicators") or {}).get("quote")) or [None])[0]
    if not (_num(px) and px > 0 and _num(at)) or not ts or not isinstance(q, dict) or not isinstance(q.get("close"), list):
        return res
    now = time.time() if now is None else now
    day = bar_day(meta)
    d = day(at)
    reg = (meta.get("currentTradingPeriod") or {}).get("regular") or {}
    st, en = reg.get("start"), reg.get("end")
    if _num(st) and _num(en) and now < en + MARGIN_S and day(st) <= d:         # 那一天還在交易（或剛收）：不是收盤價
        return res
    adj = (((res.get("indicators") or {}).get("adjclose")) or [None])[0]
    cols = [v for v in q.values() if isinstance(v, list)]
    if isinstance(adj, dict) and isinstance(adj.get("adjclose"), list):
        cols.append(adj["adjclose"])
    i = next((k for k in range(len(ts) - 1, -1, -1) if ts[k] is not None and day(ts[k]) == d), None)
    if i is None:
        if ts[-1] is None or day(ts[-1]) >= d:
            return res
        for v in cols:
            v.extend([None] * (len(ts) + 1 - len(v)))
        ts.append(_same_clock(meta, ts[-1], d))                             # 和其他根一樣用開盤那個時間：收盤時間在台北已經是隔天
        i = len(ts) - 1
    if i >= len(q["close"]) or q["close"][i] is not None:
        return res
    q["close"][i] = float(px)
    for k, m in (("high", "regularMarketDayHigh"), ("low", "regularMarketDayLow"), ("volume", "regularMarketVolume")):
        v = q.get(k)
        if isinstance(v, list) and i < len(v) and v[i] is None and _num(meta.get(m)):
            v[i] = meta[m]
    if isinstance(adj, dict) and isinstance(adj.get("adjclose"), list) and i < len(adj["adjclose"]) and adj["adjclose"][i] is None:
        adj["adjclose"][i] = float(px)                                     # 最後一天的還原收盤＝收盤
    return res
