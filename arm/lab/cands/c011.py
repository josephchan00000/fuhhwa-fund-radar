"""c011 假日前效應（Ariel 1990，S&P 500）。

美股每一次排定的休市（平日的國定假日）之前的最後一個交易日 P：第 P−d 天收盤買、第 P 天收盤賣（d＝1 就是只拿休市前一天）。
日曆排定的事（同總經策略的月底月初），照排定那天收盤進出、不另外隔一天；只用日期推算休市日，不看資料裡之後的交易日。
休市日照 NYSE 的規則推算（1971 年起；更早的年份不算）：
  元旦（1/1；星期日→隔天星期一；星期六不補休）、金恩紀念日（1 月第三個星期一，1998 起）、總統日（2 月第三個星期一）、
  耶穌受難日（復活節前的星期五）、陣亡將士紀念日（5 月最後一個星期一）、六月節（6/19，2022 起）、獨立紀念日（7/4）、
  勞動節（9 月第一個星期一）、感恩節（11 月第四個星期四）、聖誕節（12/25）；六月節、獨立紀念日、聖誕節遇星期六→前一天星期五、
  星期日→隔天星期一；1972、1976、1980 年總統大選日（11 月第一個星期一之後的星期二）。
臨時休市（2001 年 911、2012 年颶風、國葬）事先不知道，不算。P＝休市日之前照規則開市的最後一個平日（資料裡那一天沒有收盤＝用之前最近的一天）；只看 P 以前的日期。
"""
import bisect
from datetime import date, timedelta

Y0 = 1971


def _nth(y: int, m: int, wd: int, n: int) -> date:
    """y 年 m 月第 n 個星期 wd（0＝星期一）；n＝−1＝最後一個。"""
    if n > 0:
        d = date(y, m, 1)
        d += timedelta(days=(wd - d.weekday()) % 7)
        return d + timedelta(days=7 * (n - 1))
    d = date(y + (m == 12), m % 12 + 1, 1) - timedelta(days=1)
    return d - timedelta(days=(d.weekday() - wd) % 7)


def _easter(y: int) -> date:
    a, b, c = y % 19, y // 100, y % 100
    d, e = b // 4, b % 4
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = c // 4, c % 4
    l = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * l) // 451
    mo = (h + l - 7 * m + 114) // 31
    return date(y, mo, (h + l - 7 * m + 114) % 31 + 1)


def _obs(d: date) -> date:
    """遇星期六→前一天、星期日→隔天。"""
    return d - timedelta(days=1) if d.weekday() == 5 else d + timedelta(days=1) if d.weekday() == 6 else d


def holidays(y: int) -> list[date]:
    if y < Y0:
        return []
    out = []
    ny = date(y, 1, 1)
    if ny.weekday() != 5:
        out.append(_obs(ny))
    if y >= 1998:
        out.append(_nth(y, 1, 0, 3))
    out.append(_nth(y, 2, 0, 3))
    out.append(_easter(y) - timedelta(days=2))
    out.append(_nth(y, 5, 0, -1))
    if y >= 2022:
        out.append(_obs(date(y, 6, 19)))
    out.append(_obs(date(y, 7, 4)))
    out.append(_nth(y, 9, 0, 1))
    out.append(_nth(y, 11, 3, 4))
    if y in (1972, 1976, 1980):
        out.append(_nth(y, 11, 0, 1) + timedelta(days=1))
    out.append(_obs(date(y, 12, 25)))
    return sorted(x for x in out if x.weekday() < 5)


def _prev_open(h: date, hs: set) -> date:
    """休市日 h 之前最後一個照規則開市的平日（只用日期推算）。"""
    x = h - timedelta(days=1)
    while x.weekday() >= 5 or x in hs:
        x -= timedelta(days=1)
    return x


def _windows(days: list[str], d: int) -> list[tuple[int, int]]:
    """[(買的那天, 賣的那天＝休市前最後一個交易日)]，照時間排、不重疊。"""
    if not days:
        return []
    out, last_q = [], -1
    for y in range(int(days[0][:4]), int(days[-1][:4]) + 1):
        hs = set(holidays(y - 1) + holidays(y) + holidays(y + 1))
        for h in holidays(y):
            pre = _prev_open(h, hs).isoformat()
            if pre > days[-1]:
                continue
            q = bisect.bisect_right(days, pre) - 1
            e = q - d
            if e < 0 or e <= last_q:
                continue
            out.append((e, q))
            last_q = q
    return out


def trades(C, p, lag, now=False):
    d = int(p["d"])
    T = C.T
    out = [(e, e, q, q) for e, q in _windows(C.cal, d) if e >= C.s0 and q < T]
    if not now or not T or not C.fut:
        return out, {}
    days = list(C.cal) + list(C.fut)
    last = T - 1
    for e, q in _windows(days, d):
        if q <= last:
            continue
        if e <= last < q:
            return out, {"st": "sell" if q == last + 1 else "hold", "e": e, "ed": days[e], "qd": days[q]}
        if e == last + 1:
            return out, {"st": "buy", "ed": days[e], "qd": days[q]}
        return out, {"st": "wait", "ed": days[e], "qd": days[q]}
    return out, {"st": "wait"}
