"""Yahoo 日線的股數單位改對：v3px、yh、yhl 的每一天都要是「當時價 × 之後每一件配股、減資、改面額的倍數」。

Yahoo 會往前換算配股、減資、改面額，但常弄錯：整件沒換（台境 2024-11 一拆二，看起來一天跌一半）、只換除權前幾天（牧德 2025-11、南港 2025-09）、
晚一兩天到兩個月才換（川湖 2017-08 那種一天假跌 17%、隔天假漲 25%；富強鑫 2018-07）、換了兩次（杏輝 2026-08）、只換一部分（晟德 2013-09）、
除權息前一天只有收盤先扣（約 1,700 天，多半 2013～2018）、減資只換股數沒算退回的錢（長榮 2022，看起來一天假跌一成多）。
準繩是官方的：月底收盤（證交所、櫃買）與除權前一天的收盤；事件與倍數看 arm/lab/epsunit.events()。中間的日子用兩件事判斷單位：
當時價一定落在升降單位上、一天漲跌不會超過漲跌停。退還現金的減資，減資前的價格＝（當時價 − 每股退的錢）× 倍數，拿著的人這一天不賺不賠。
只改和官方對不上的；改過之後再跑不會再改（沒有另外記號）。抓完長歷史就要跑：collect.backfill_yahoo、backfill_yahoo_long、v3data.run 最後都會叫 run()。
整批重跑：TZ=Asia/Taipei python3 scripts/fix_yahoo_unit.py [--dry]
"""
from __future__ import annotations

import bisect
import math
import statistics

from . import epsunit, eqfacts, market, store, trades

TOL = 0.006                  # 倍數（取對數）差 0.6% 以內算一樣
MIN = 0.008                  # 倍數不到 0.8% 的不看
PRE, POST, HALF = 15, 45, 130        # 事件前後幾個交易日內才考慮「單位錯幾天」；整件漏換看前後各半年
SWITCH, BREAK, ANCHOR = 2.0, 3.0, 50.0   # 單位換一次、一天漲跌超過漲跌停、和官方收盤對不上的代價（升降單位對不上一天最多 1，隨便一個價平均 0.5）


def limit(d: str) -> float:
    return 0.078 if d < "2015-06-01" else 0.108


def tol(g: float) -> float:
    """量出來的倍數（對數）和事件的倍數差多少以內算同一件：小的要更準，不然隨便一個偏差都對得上。"""
    return max(0.0015, min(TOL, 0.08 * abs(g)))


def off_tick(p: float) -> float:
    r = p / trades.tick(p)
    return abs(r - round(r))


def solve(t: list[str], px: list, ev: list[tuple], cash: list[tuple], official: dict[str, float], eves: list[str] | tuple = (), ref: dict[str, tuple] | None = None) -> tuple[list[float], dict[int, float]]:
    """（每一天開高低收要乘的倍數，1＝不用改；{第幾天: 只有收盤要乘的倍數}）。px＝[(開, 高, 低, 收)]；ev＝[(日期, 倍數, 種類)]；cash＝現金增資 [(除權日, 倍數)]；
    official＝{日期: 官方收盤}；eves＝所有除權息日的前一天；ref＝{減資日: (停牌前收盤, 交易所的參考價)}（2026-06 起才有）。"""
    n, ix = len(t), {d: i for i, d in enumerate(t)}
    raw = {ix[d]: math.log(p / px[ix[d]][3]) for d, p in sorted(official.items()) if d in ix and px[ix[d]][3]}      # 官方 ÷ Yahoo
    if not raw:
        return [1.0] * n, {}
    at = {d: bisect.bisect_left(t, d) for d, *_ in ev + cash}

    def level(lo: int, hi: int, other: list) -> float | None:              # [lo, hi) 裡的官方收盤，扣掉別的事件之後的中位數
        v = [raw[i] + sum(g for j, g in other if j > i) for i in raw if lo <= i < hi]
        return statistics.median(v) if v else None
    use, got = [], {}                                                      # got＝減資：Yahoo 換了多少
    for d, k, kind in ev:                                                  # 退還現金的減資：Yahoo 的倍數含退回的錢，照它的
        i, g = at[d], math.log(k)
        if kind == "cut" and g > 0:
            oth = [(at[e[0]], math.log(e[1])) for e in ev if e[0] != d]
            cd = sorted(at[x] for x, _ in cash)                         # 現金增資會讓前後的水準不一樣，量到那天為止
            a = level(max([i - HALF, 0, *[x for x in cd if x <= i]]), i, oth)
            b = level(i, min([i + HALF, *[x for x in cd if x > i]]), oth)
            if a is not None and b is not None:
                got[i] = b - a
                if max(0.004, 0.03 * g) < b - a < 0.998 * g:
                    g = b - a
        use.append((d, i, g))
    unit = [math.exp(sum(g for _, j, g in use if j > i)) for i in range(n)]
    # 整段的單位：從最新的官方收盤往回走，兩個官方收盤之間多了或少了某一件事件的倍數（那件在前後半年內）＝單位錯；其他的差（現金增資被整段換算）不動
    eve = {ix[d] for d in eves if d in ix}
    odd = {i for i in eve if (p := px[i])[2] and p[1] and p[3] and not p[2] * 0.9995 <= p[3] <= p[1] * 1.0005}     # 除權息前一天只有收盤錯的，先不當準繩
    pts = [i for i in sorted(raw) if i not in odd] or sorted(raw)
    lc = {i: raw[i] + math.log(unit[i]) for i in pts}
    ok = {j for _, j, g in use}
    exi = {ix[d] + 1 for d in eves if d in ix} | {at[d] for d, _ in cash}
    base, lv, hi = [0.0] * n, 0.0, n

    part = []                                                              # 只換了一部分的配股、改面額（晟德 2013-09）：前後各三個官方收盤都很整齊、中間沒有現金增資 → 量到差多少就是多少
    for (d, i, g), (_, _, kind) in zip(use, ev):
        x, y = [j for j in pts if j < i - 1][-3:], [j for j in pts if j >= i][:3]
        if kind == "cut" or len(x) < 3 or len(y) < 3 or any(x[0] < at[c] <= y[-1] for c, _ in cash) or any(x[0] < j <= y[-1] and j != i for _, j, _ in use):
            continue
        u, w = [lc[j] for j in x], [lc[j] for j in y]
        z = statistics.median(u) - statistics.median(w)
        if max(u) - min(u) < 0.002 and max(w) - min(w) < 0.002 and abs(z) > MIN and abs(z) < 1.1 * abs(g) and z * g > 0:
            part.append((i, z))

    def match(dl: float, a: int, b: int) -> float | None:                 # 差的正好是附近哪一件（或哪兩件）的倍數
        gs = [g for _, j, g in use if a - HALF <= j <= b + HALF and abs(g) > MIN]
        two = [x + y for m, x in enumerate(gs) for y in gs[m + 1:]]
        z = min([z for x in gs + two for z in (x, -x)] + [z for j, z in part if a < j <= b], key=lambda x: abs(x - dl), default=None)
        return z if z is not None and abs(z - dl) <= tol(z) else None
    b = pts[-1]
    for m in range(len(pts) - 2, -1, -1):
        a = pts[m]
        dl = lc[a] - lc[b]
        if abs(dl) <= 0.003:
            b = a
            continue
        nx = lc[pts[m - 1]] - lc[b] if m else None                         # 再前一個官方收盤又回到原來的水準，或這一個對不上、再前一個對得上 → 這一個是幾天的事或雜訊，跳過
        z = match(dl, a, b)
        if nx is not None and (abs(nx) <= 0.003 or z is None and match(nx, pts[m - 1], b) is not None):
            continue
        if z is None:
            b = a
            continue
        # 從哪一天起換：換回當時價要落在升降單位上（看得出來才用）、沒有超過漲跌停的跳動、跳動最小；事件當天、除息日優先
        old, new = [0.0], [0.0]
        for i in range(a + 1, b + 1):
            q = [p / unit[i] for p in px[i] if p]
            for acc, m in ((old, math.exp(lv + z)), (new, math.exp(lv))):
                acc.append(acc[-1] + (statistics.mean(off_tick(p * m) for p in q) * 2 if q else 0.0))
        fit = [old[x - a - 1] + new[-1] - new[x - a - 1] for x in range(a + 1, b + 1)]
        use_tick = b - a >= 5 and min(fit) < 0.25 * (b - a)
        best = None
        for x in range(a + 1, b + 1):
            c = (0.0 if x in ok else 0.5 if x in exi else 1.5) + (fit[x - a - 1] if use_tick else 0.0)
            p0, p1 = next((px[y][3] for y in range(x - 1, a - 1, -1) if px[y][3]), None), px[x][3]
            if p0 and p1:
                r = abs(math.log(p1 / p0) - z)
                c += r + (BREAK if r > limit(t[x]) else 0.0)
            if best is None or c < best[0]:
                best = (c, x)
        for i in range(best[1], hi):
            base[i] = lv
        lv, hi, b = lv + z, best[1], a
    for i in range(hi):
        base[i] = lv
    for (d, i, g), (_, k, kind) in zip(use, ev):                            # 減資如果有退股款（每減一股退 10 元），參考價是（前收 − 退的錢）× 倍數，和 Yahoo 自己換的一樣把錢算進去；有交易所參考價就用它；沒有的，復牌那天的高低不能超過參考價的漲跌停，兩種都可以就看開盤和股價高低
        m = next((j for j in range(i - 1, -1, -1) if px[j][3]), None)
        if kind != "cut" or k <= 1 or m is None or not px[i][0]:
            continue
        k0 = math.log(k)
        p0, p1, back = px[m][3] * math.exp(base[m]) / unit[m], px[i][0] * math.exp(base[i]) / unit[i], 10 * (1 - 1 / k)
        if p0 <= 1.2 * back:
            continue
        less = math.log(ref[d][1] / ref[d][0]) - k0 if ref and d in ref else math.log(1 - back / p0)
        if less > -0.002:
            continue
        less = -k0 if abs(k0 + less) < MIN else less                       # 股價 10 元上下退股款：前後股價差不多，等於不用換
        # 現在換了多少：比較像只換股數，還是已經把退的錢算進去；前後沒有官方收盤可量的（剛減資），看復牌開盤比停牌前收盤跳了多少
        y = (math.log(px[m][3] / ref[d][0] / unit[i]) if ref and d in ref else got[i] if i in got else k0 + math.log(px[i][0] / px[m][3])) + base[m] - base[i]
        if abs(y - k0) >= abs(y - k0 - less):
            continue
        far = [(max(abs(math.log(x * math.exp(base[i]) / unit[i] / r)) for x in px[i] if x) > limit(t[i]), abs(math.log(p1 / r))) for r in ((p0 - back) * k, p0 * k)]
        hint = 0.04 if p0 >= 20 else -0.04 if p0 < 12 else 0.0              # 彌補虧損的減資幾乎都是低價股（淨值低於 10 元才有虧損要補）
        if ref and d in ref or (far[0][0], far[0][1] - hint) < far[1]:
            base = [x + less if j < i else x for j, x in enumerate(base)]
            unit = [x * math.exp(less) if j < i else x for j, x in enumerate(unit)]
    base = [round(math.exp(x), 9) for x in base]
    out = list(base)
    # 除權息前一天只有收盤錯（Yahoo 把那天的收盤先扣掉權息，開高低沒有）：收盤不在當天高低之間，換成官方收盤就在 → 只改收盤
    only: dict[int, float] = {}
    cl = [p[3] for p in px]
    gap = {i: raw[i] + math.log(unit[i] / base[i]) for i in raw}           # 整段改過之後和官方還差多少（現金增資被整段換算的那種，不動）

    def fix_close(sure: bool) -> None:
        for i in sorted(eve & set(raw)):
            pre = [gap[j] for j in pts if j < i and out[j] == base[j]][-3:] or [gap[j] for j in pts if j > i][:3]
            if i in only or not pre or out[i] != base[i]:
                continue
            c, lo, hi = gap[i] - statistics.median(pre), px[i][2], px[i][1]
            if abs(c) > 0.003 and lo and hi and lo * 0.9995 <= cl[i] * math.exp(c) <= hi * 1.0005 and not (sure and lo * 0.9995 <= cl[i] <= hi * 1.0005):
                only[i] = math.exp(c)
                cl[i] *= only[i]
                raw[i] -= c
                gap[i] -= c
    fix_close(True)
    # 連續幾天整根都錯（現金增資除權前幾天、除權後晚幾天才換）：一天一天判斷
    win: list[list[int]] = []
    for i in sorted(j for j in at.values() if 0 < j < n):
        a, b = max(i - PRE, 0), min(i + POST, n - 1)
        if win and a <= win[-1][1]:
            win[-1][1] = b
        elif a < b:
            win.append([a, b])
    for a, b in win:
        side = [(statistics.median(v) if (v := [gap[i] for i in gap if lo <= i < hi]) else None) for lo, hi in ((max(a - HALF, 0), a), (b + 1, b + HALF))]
        la, lb = (side[0] if side[0] is not None else side[1]), (side[1] if side[1] is not None else side[0])
        cx = [at[d] for d, _ in cash if a <= at[d] <= b]
        if la is None or abs(la - lb) > TOL and len(cx) != 1:              # 前後不一樣又不是這段裡的現金增資造成的 → 看不清楚，不改
            continue
        lam = [la if not cx or i < cx[0] else lb for i in range(a, b + 1)] if abs(la - lb) > TOL else [lb] * (b - a + 1)
        ks = [g for _, j, g in use if a <= j <= b and abs(g) > MIN] + [math.log(k) for d, k in cash if a <= at[d] <= b and abs(math.log(k)) > MIN]
        st = sorted({round(x * math.exp(y), 9) for x in {base[a], base[b]} for g in ks for y in (0, g, -g)} | {base[a], base[b]})
        for i in [i for i in raw if a <= i <= b]:                          # 官方收盤量到差多少就是多少，只要大小像附近的某一件
            c = gap[i] - lam[i - a]
            if any(0.6 < c / g < 1.4 for x in ks for g in (x, -x)) and all(abs(math.log(base[i] / x) + c) > 0.003 for x in st):
                st.append(round(base[i] * math.exp(c), 9))
        if len(st) < 2:
            continue
        fit = [2 * statistics.mean(off_tick(p * base[i] / unit[i]) for p in px[i] if p) for i in range(max(a - 30, 0), a) if px[i][3]]
        tk = abs(la) < 1e-3 and abs(lb) < 1e-3 and len(fit) >= 10 and statistics.mean(fit) < 0.2     # 換回當時價真的落在升降單位上，這個證據才能用（倍數有誤差的、後面還有別的偏差的不行）
        if not tk:                                                         # 沒有升降單位可看，只有差很多的（超過漲跌停）才分得出是哪一天
            st = [x for x in st if x in (base[a], base[b]) or min(abs(math.log(x / base[a])), abs(math.log(x / base[b]))) > 0.12]
        lab = [min(range(len(st)), key=lambda s: abs(st[s] - base[i])) for i in (a, b)]
        cost, back = [0.0 if s == lab[0] else ANCHOR * 9 for s in range(len(st))], []
        for i in range(a + 1, b + 1):
            now, prev, L, w = cl[i], cl[i - 1], limit(t[i]), math.log(unit[i]) - lam[i - a]
            res = [abs(raw[i] - math.log(x) + w) for x in st] if i in raw else [1.0]
            new, bk = [], []
            for s, x in enumerate(st):
                q = [p * x / math.exp(w) for p in (*px[i][:3], now) if p] if now else []
                e = 2 * sum(off_tick(p) for p in q) / len(q) if q and tk else 0.0
                e += min(ANCHOR, (res[s] - min(res)) / 0.001) if min(res) <= 0.004 else 0.0        # 離哪一種單位都遠的官方收盤（快照日差一天）不當準繩
                c = [cost[z] + (SWITCH if z != s and (base[i] == base[i - 1] or abs(x / st[z] - base[i] / base[i - 1]) > 1e-6) else 0.0)
                     + (BREAK if now and prev and abs(math.log(now * x / (prev * st[z]))) > L else 0.0) for z in range(len(st))]
                z = min(range(len(st)), key=c.__getitem__)
                new.append(c[z] + e)
                bk.append(z)
            cost = new
            back.append(bk)
        s = lab[1]
        for i in range(b, a, -1):
            out[i] = st[s]
            s = back[i - a - 1][s]
    fix_close(False)
    return out, only


def by_day(t: list[str], px: list, ev: list[tuple], day: dict[str, list]) -> list[float]:
    """每天都有官方收盤的那一段（2026-06 起的 data/lab/mkt）：連續幾天整段差同一個倍數、前後又都對得上 → 照官方改（Yahoo 會在除權息、現金增資前 5～8 天多扣一次）。"""
    out, n = [1.0] * len(t), len(t)
    unit = lambda d: math.exp(sum(math.log(k) for e, k, _ in ev if e > d))       # noqa: E731
    g = [(i, math.log(day[t[i]][3] * unit(t[i]) / px[i][3])) for i in range(n) if t[i] in day and px[i][3]]
    a = 0
    while a < len(g):
        pre = [x for _, x in g[max(a - 5, 0):a]]
        if len(pre) < 3 or abs(g[a][1] - statistics.median(pre)) <= 0.003:
            a += 1
            continue
        lv = statistics.median(pre)
        b = next((j for j in range(a, len(g)) if abs(g[j][1] - lv) <= 0.003), None)
        nx = [x for _, x in g[b:b + 5]] if b is not None else []
        if b is None or b - a > PRE or len(nx) < 3 or abs(statistics.median(nx) - lv) > 0.003:      # 沒有回到原來的水準（減資退股款、現金增資被整段換算）：不動
            a += 1
            continue
        for i, x in g[a:b]:
            if all(not p or not q or abs(math.log(q * unit(t[i]) / p) - x) <= min(0.004, abs(x - lv) / 2) for p, q in zip(px[i][:3], day[t[i]])):      # 開高低也差一樣多才是整根錯；只有收盤錯的留給 solve
                out[i] = math.exp(x - lv)
        a = b
    return out


def run(only_codes: set[str] | None = None, *, dry: bool = False) -> list[tuple[str, str, list[str]]]:
    """→ [(哪一份, 代號, 改了哪幾段)]。only_codes＝只看這幾檔（剛下載的）；None＝全部。"""
    ev, no = epsunit.events(), eqfacts.rights()
    R = trades.Raw()
    allev = trades.load_ev()
    cal = sorted(set(store.read("v3px", "2330")["t"]) | set(store.read("yh", "2330")["q"]))
    prev = lambda d: cal[bisect.bisect_left(cal, d) - 1]                   # noqa: E731
    day: dict[str, dict] = {}
    for d, doc in store.load("mkt"):
        for c, q in [*(doc.get("q_tw") or {}).items(), *(doc.get("q_tp") or {}).items()]:
            if q and q[3] and len(c) == 4:
                day.setdefault(c, {})[d] = q[:4]
    ref: dict[str, dict] = {}
    for d, c, p, r, _ in (store.read_json("unitchg.json") or {}).get("rows") or []:
        if p and r and r > p * 0.5:
            ref.setdefault(c, {})[d] = (p, r)
    done = []
    codes = sorted(c for c in set(ev) | set(allev) | {c for c, _ in no} if only_codes is None or c in only_codes)
    for kind in ("v3px", "yh", "yhl"):
        have = set(store.dates(kind))
        for c in codes:
            doc = store.read(kind, c) if c in have else None
            if not doc or kind == "v3px" and doc.get("src") != "yahoo":
                continue
            if kind == "v3px":
                t, px = doc["t"], list(zip(doc["o"], doc["h"], doc["l"], doc["c"]))
            else:
                t = sorted(doc["q"])
                px = [tuple(doc["q"][d][:4]) for d in t]
            if not t:
                continue
            off, eves = dict(R.me.get(c) or []), []
            for x in allev.get(c) or []:                                   # 除權息前一天的官方收盤
                i = bisect.bisect_left(t, x[0]) - 1
                if i >= 0 and x[1] and x[0] <= t[-1] and t[i] == prev(x[0]):
                    off[t[i]] = x[1]
                    eves.append(t[i])
            cash = [(d, 1 / x) for d, x, _ in eqfacts.stock_events(c, raw=True) if x and (c, d) in no]
            e1, c1 = [e for e in ev.get(c) or [] if t[0] < e[0] <= t[-1]], [x for x in cash if t[0] < x[0] <= t[-1]]
            C, only = by_day(t, px, e1, day.get(c) or {}), {}
            px = [tuple(None if p is None else round(p * m, 4) for p in q) if m != 1.0 else q for m, q in zip(C, px)]
            off.update({d: q[3] for d, q in (day.get(c) or {}).items()})
            for _ in range(4):                                             # 改過之後再看一次，到沒有東西要改為止
                x, y = solve(t, px, e1, c1, off, eves, ref.get(c))
                if not y and all(abs(math.log(z)) <= 0.0005 for z in x):
                    break
                C = [a * b for a, b in zip(C, x)]
                only.update({i: only.get(i, 1.0) * k for i, k in y.items()})
                px = [tuple(None if p is None else round(p * x[i] * (y.get(i, 1.0) if m == 3 else 1.0), 4) for m, p in enumerate(q)) for i, q in enumerate(px)]
            else:
                market.log(f"[Yahoo 單位] {kind} {c} 改了四次還沒有停")
            bad = [i for i, x in enumerate(C) if abs(math.log(x)) > 0.0005]
            if not bad and not only:
                continue
            runs, s = [], bad[0] if bad else 0
            for i, j in zip(bad, bad[1:] + [None]):
                if j is None or j != i + 1 or abs(C[j] / C[i] - 1) > 1e-6:
                    runs.append((t[s], t[i], round(C[i], 4)))
                    s = j
            done.append((kind, c, [f"{a}～{b}×{k}" for a, b, k in runs] + [f"{t[i]} 收盤×{k:.4f}" for i, k in sorted(only.items())]))
            if dry:
                continue
            f = lambda x, k: None if x is None else round(x * k, 4)       # noqa: E731
            if kind == "v3px":
                for h in ("o", "h", "l", "c", "a"):
                    if doc.get(h):
                        for i in bad:
                            doc[h][i] = f(doc[h][i], C[i])
                for i, k in only.items():
                    doc["c"][i] = f(doc["c"][i], k)
                    if doc.get("a"):
                        doc["a"][i] = f(doc["a"][i], k)
                for i in bad:
                    doc["v"][i] = None if doc["v"][i] is None else round(doc["v"][i] / C[i])
            else:
                for i in bad:
                    q = doc["q"][t[i]]
                    doc["q"][t[i]] = [f(x, C[i]) for x in q[:4]] + [None if q[4] is None else round(q[4] / C[i])] + list(q[5:])
                for i, k in only.items():
                    doc["q"][t[i]][3] = f(doc["q"][t[i]][3], k)
            store.write(kind, c, doc)
    return done
