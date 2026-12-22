"""每股盈餘、每股淨值、現金股利 → 換成「現在的股數」（docs 沒有獨立規格；說明在 wiki/lab/company.md「每股數字的股數單位」）。

公開資訊觀測站的每股盈餘是「當年累計」，單季＝累計相減。年中配股、改面額之後，公司把當年累計改成新股數算，相減就把兩種股數混在一起：
緯穎 2026 第三季 152.0（舊股數、上半年）→ 94.0（新股數、前三季），相減＝ −62.34，實際約 +43。
哪一份財報開始用新股數，各家不一樣（期限前三、四週才除權的多半要到下一份；退還現金的減資不追溯，只加權）→ 看那一家的
「淨利 ÷ 每股盈餘」在哪一份跳了一個配股倍數，看不出來才照日期。

倍數 k＝舊股數 ÷ 新股數（和股價的換算同方向）：配股 10% → 1/1.1；面額 10 元改 1 元 → 0.1；減資一半 → 2。
"""
from __future__ import annotations

import math
import statistics as st
from datetime import date

from . import store

QEND = {1: "03-31", 2: "06-30", 3: "09-30", 4: "12-31"}
NEAR = 45            # 除權日離期限幾天以內，才考慮「前一份就換了」「下一份才換」
REG = 80             # 每股淨值用的是登記完的股數：配股除權後最慢 54 個交易日
MIN_G = 0.03         # 倍數 3% 以上才直接比股數（再小的分不出來）
NEAR_CUT = 100       # 減資：帳上在減資基準日就換了，恢復買賣最慢隔三個月（虹光 2380：3/31 就換、6/29 才恢復）


def _ql(k: tuple) -> str:
    return f"{k[0]}-{QEND[k[1]]}"


def _days(a: str, b: str) -> int:
    return (date.fromisoformat(b) - date.fromisoformat(a)).days


def cut_ratio(b: float, ref: float, x: float | None, bv: float | None = None) -> float:
    """減資的股數倍數。彌補虧損＝參考價 ÷ 停牌前收盤；退還現金（每股退 10 元 × 減資比）的參考價少了退回的錢，要另外算。
    x＝實際的前後股數比（月底發行股數或兩份財報的股本）→ 挑近的那一個（同時有增資的，股數比會偏小）；參考價比停牌前還低的（中環：同一天還發股利）直接用股數比；
    還沒有股數 → 每股淨值 10 元以上的沒有虧損可以彌補，當退還現金。"""
    f = ref / b
    q = (ref - b) / (ref - 10) if ref > 10 and b < ref else 0          # ref＝(b − 10q) ÷ (1 − q)
    k = 1 / (1 - q) if 0 < q < 0.95 else f
    if x and x > 1.005:
        return x if f < 1 else min((f, k), key=lambda v: abs(math.log(x / v)))
    return k if (bv or 0) >= 10 else f


def _cut_shares(mp: dict, cap: list, ex: str) -> float | None:
    """減資前後的股數比：恢復買賣日前後的月底發行股數（前＝兩個月前，停牌以前；後＝當月底或之後第一個）；
    月底還沒到就看最近兩份財報的股本（cap＝[(季底, 股本)]）。"""
    ys = sorted(mp)
    a = [y for y in ys if y < ex[:7]]
    z = [y for y in ys if y >= ex[:7]]
    s0, s1 = (mp[a[-2] if len(a) > 1 else a[-1]][1] if a else None), (mp[z[0]][1] if z else None)
    if s0 and s1 and s0 / s1 > 1.005:
        return s0 / s1
    c = [v for d, v in cap if d < ex and _days(d, ex) < 200 and v]
    return c[-2] / c[-1] if len(c) > 1 and c[-2] / c[-1] > 1.005 else None


# shortcut: 2026-06 以前的減資、改面額是用月底股數與 Yahoo 推出來的（unit_old.json）。升級：要用到小公司的歷史 EPS 時，補證交所、櫃買 2013 年起的減資與面額變更表
@store.memo("divtw", "v3div", "stkdiv.json", "unitchg.json", "unit_old.json", "fin", "fsq")
def events() -> dict[str, list[tuple]]:
    """{代號: [(日期, k, 'stk'|'par'|'cut')]}，2013 年起。配股：官方除權息表；減資、改面額：官方表（unitchg，2026-06 起），
    更早的與官方表查不到倍數的配股用 unit_old.json（scripts/run_unit_old.py，兩個來源對出來的固定歷史）。"""
    from . import company, eqfacts
    from . import packtest as PT
    old = store.read_json("unit_old.json", {}) or {}
    out: dict[str, dict] = {}
    for d, c, k, kind, _ in old.get("rows") or []:
        out.setdefault(c, {})[d] = (k, kind)
    tw, tp, _ = eqfacts._ex_tables()
    off = {(c, d): k for c, v in PT.share_events().items() for d, _, k in v}
    for c in set(tw) | set(tp):
        for d, x, _ in eqfacts.stock_events(c):
            k = off.get((c, d))
            k = k if k is not None else 1 / x if x and d < "2026-06" else None    # 2026-06 起看官方明細；還沒抓到的下一班再算
            if k and abs(k - 1) > 0.0005:
                out.setdefault(c, {}).setdefault(d, (k, "stk"))
    mp, caps, bv = company.month_px(), {}, {}
    un = [r for r in (store.read_json("unitchg.json", {}) or {}).get("rows") or [] if r[2] and r[3]]
    need = {r[1] for r in un}
    for key, doc in store.load("fsq"):
        if key >= "2026":                                                 # 官方表 2026-06 起，只要今年以後的財報
            for m in ("sii", "otc"):
                for c, d in (doc.get(f"bs_{m}") or {}).items():
                    if c in need:
                        q = f"{key[:4]}-{QEND[int(key[5])]}"
                        caps.setdefault(c, []).append((q, d.get("cap")))
                        bv.setdefault(c, []).append((q, d.get("bvps")))
    for d, c, b, ref, kind in un:
        x = _cut_shares(mp.get(c) or {}, sorted(caps.get(c) or []), d)
        v = [y for q, y in sorted(bv.get(c) or []) if q < d]
        out.setdefault(c, {})[d] = (ref / b, "par") if kind in (1, 3) else (cut_ratio(b, ref, x, v[-1] if v else None), "cut")
    return {c: sorted((d, k, kind) for d, (k, kind) in v.items()) for c, v in out.items()}


def locate(days: list[str], N: list, ex: str, k: float, *, cut: bool = False, weigh: bool = False, late: int = NEAR, early: int = 0, err: list | None = None) -> tuple[int, bool] | None:
    """→ (第幾份開始用新股數, 是不是追溯)；看不出來＝None。days＝每一份的日期（期限或季底）；N＝每一份的股數（淨利 ÷ 每股盈餘，
    或權益 ÷ 每股淨值），算不出＝None；weigh＝可能沒追溯、只加權；late／early＝事件後最慢、事件前最早幾天反映在那個數字上；err＝每一份股數的四捨五入誤差（比例）。"""
    i = next((j for j, d in enumerate(days) if d >= ex), len(days))
    g = -math.log(k)

    def r(j):
        return math.log(N[j] / N[j - 1]) if 0 < j < len(N) and N[j] and N[j - 1] else None
    opt = [(i, True)]
    opt += [(j, True) for j in (i - 1, i - 2) if j >= 0 and _days(days[j], ex) <= (early or (NEAR_CUT if cut else NEAR))]
    if i < len(days) and _days(ex, days[i]) <= late:
        opt.append((i + 1, True))
    if weigh:
        opt.append((i, False))
    js = [j for j in {o[0] for o in opt} if r(j) is not None]
    need = {o[0] for o in opt if o[0] < len(days)}
    seen = [j for j in js if abs(r(j) - g) < 0.2 * abs(g)]
    if len(js) < len(need) and len(seen) == 1:                # 有的位置看不到，但有一格剛好跳了這個倍數
        return seen[0], True
    if js and len(js) == len(need):                           # 每個候選的位置都看得到才比；差不多就照日期（min 取最前面的）
        def cost(o):
            return sum(abs(r(j) - (g if o[1] and j == o[0] else 0)) for j in js)
        best = min(opt, key=lambda o: (round(cost(o), 3), opt.index(o)))
        e = sum((err[j] or 0) + (err[j - 1] or 0) for j in js) if err else 0.0
        if weigh and best[0] < len(days) and 0.1 < r(best[0]) / g < 0.9 and abs(g) > 2 * e:      # 只跳一部分＝加權平均
            return best[0], False
        rest = [cost(o) for o in opt if o[0] != best[0]]
        if (abs(r(best[0]) - g) if best[0] < len(days) else cost(best)) - e < 0.5 * abs(g) and (not rest or min(rest) - cost(best) > e):            # 解釋得通、和次好的分得開
            return best
    return None


def by_date(days: list[str], ex: str) -> int:
    """看不出來就照日期：期限前兩週內才除權 → 那一份多半已經送出去了，下一份才換。"""
    i = next((j for j, d in enumerate(days) if d >= ex), len(days))
    return i + 1 if i < len(days) and _days(ex, days[i]) < 15 else i


def by_level(S: list, err: list, W: list, mv: list[float], g: float, cand: list[int], due: int) -> int | None:
    """直接看每一份的股數是舊的還是新的 → 第幾份起是新股數；看不出來＝None。S＝那一份的「淨利 ÷ 每股盈餘」（別的事件已換成現在的），
    W＝帳上股數換成現在的、當年平均；mv＝那一年到那一季股數變了多少（現金增資多的那一份，平均抓不準）；g＝這一件的倍數（對數）；cand＝可能的那幾份；due＝另一個算法說是第幾份。"""
    x = [math.log(p / q) if p and q else None for p, q in zip(S, W)]

    def side(js, add):                                        # 離得最近、四捨五入誤差小的四份
        return [x[j] - add for j in js if x[j] is not None and err[j] < max(0.02, 0.1 * abs(g))][:4]
    old, new = side(range(cand[0] - 1, max(cand[0] - 9, -1), -1), g), side(range(cand[-1] + 1, min(cand[-1] + 9, len(S))), 0.0)
    ref = new if len(new) > 1 else old
    if len(ref) < 2:
        return None
    c = st.median(ref)                                        # 這一家平常就差多少（特別股、庫藏股）
    s = max(st.median(abs(v - c) for v in w) for w in (old, new) if len(w) > 1)
    if abs(c) > 0.15 or s > 0.3 * abs(g):
        return None
    see = [(j, x[j] - c, err[j] + s + mv[j] / 2 + 0.005) for j in cand if x[j] is not None and err[j] + s + mv[j] / 2 + 0.005 < 0.4 * abs(g)]       # 誤差太大的看不出來
    if not see:
        return None
    cost = {i: sum(min(abs(v - (g if j < i else 0.0)) / e, 9.0) for j, v, e in see) for i in [*cand, cand[-1] + 1]}
    best = min(cost.values())
    ok = [i for i in cost if cost[i] < best + 1.5]            # 差不多好的都算：中間有一份看不出來時會有兩個以上 → 選離 due 最近的
    i = min(ok, key=lambda i: (abs(i - due), i))
    if any(min(ok) <= j < max(ok) for j, _, _ in see) or any(abs(v - (g if j < i else 0.0)) > 0.25 * abs(g) for j, v, _ in see):
        return None                                           # 有一份兩邊都不像（加權平均、同時有增資）
    return i


def convert(cum: dict, ev: list[tuple]) -> dict:
    """cum＝{(年, 季): {"eps": 當年累計, "n": 當年累計淨利, "bv": 每股淨值, "eq": 權益}} → 現在股數的
    {"eps": {季底: 單季}, "fy": {年: 全年}, "bv": {季底: 每股淨值}, "k": {季底: 那一份財報的倍數}}。
    單季＝兩份累計各自換成現在的股數再相減；沒有追溯的減資（那一份到年底的累計都是加權平均）＝單季淨利 ÷ 股數，
    股數取那一家在事件前最近一份「淨利 ÷ 每股盈餘」換成現在的（特別股股利、庫藏股自然算在裡面）。"""
    from . import packtest as PT
    ks = sorted(cum)
    dl, qe = [PT.deadline(_ql(k)) for k in ks], [_ql(k) for k in ks]

    def ratio(a, b, lo):
        return a / b if a and b and abs(b) >= lo and a * b > 0 else None
    B = [ratio(cum[k].get("eq"), cum[k].get("bv"), 1.0) for k in ks]
    N = [ratio(cum[k].get("n"), cum[k].get("eps"), 0.2) for k in ks]
    S = [ratio(cum[k].get("n"), cum[k].get("eps"), 0.03) for k in ks]
    er = [0.005 / abs(cum[k]["eps"]) if cum[k].get("eps") else None for k in ks]

    def jump(j, k):                                           # 第 j 份的股數跳了這個倍數的幾成
        return math.log(S[j] / S[j - 1]) / -math.log(k) if 0 < j < len(ks) and S[j] and S[j - 1] else None
    K, KB, wy, pos = [1.0] * len(ks), [1.0] * len(ks), {}, []
    for ex, k, kind in ev:
        cut = kind == "cut"
        hit = locate(qe, B, ex, k, cut=cut, late=REG if kind == "stk" else 0, early=130 if cut else REG)      # 減資、改面額：恢復買賣以前就登記完了
        b = hit[0] if hit else next((j for j, d in enumerate(qe) if d >= ex), len(qe))
        ref = None if hit else next((x for x in B[b:b + 3] if x), None)       # 看不出跳在哪一份：和事件後的股數一樣多的就是換過了
        while ref and b and B[b - 1] and _days(qe[b - 1], ex) <= 130 and abs(math.log(k)) > 0.05 and abs(math.log(abs(B[b - 1] / ref))) < 0.3 * abs(math.log(k)):
            b -= 1
        if not hit and 1 < b < len(ks) and B[b - 1] and B[b - 2] and abs(math.log(B[b - 1] / B[b - 2])) < 0.3 * abs(math.log(k)):
            b = next((j for j, d in enumerate(qe) if d >= ex), len(qe))    # 退回去的那一格前後一樣多：不是在那裡換的（是同一季有現金增資，看起來像）
        for j in range(min(b, len(ks))):
            KB[j] *= k
        if cut and hit:                                       # 減資：帳上哪一季換了股數看得到 → 前一份就追溯、那一份追溯，不然就是加權
            x, y = jump(b - 1, k), jump(b, k)
            got = (b - 1, True) if x and 0.8 < x < 1.25 else (b, True) if y and 0.9 < y < 1.1 else (b, False)
        else:
            got = locate(dl, S, ex, k, cut=cut, weigh=cut, err=er)
        i, back = got or (min(b, by_date(dl, ex)) if cut else by_date(dl, ex), not cut)
        pos.append([i, back, b])
    cur = [B[j] / KB[j] if B[j] else None for j in range(len(ks))]          # 帳上股數，現在的單位
    W, mv = [], []
    for j, z in enumerate(ks):                                              # 當年到那一季底的平均股數
        v = [cur[x] for x in range(max(j - z[1], 0), j + 1) if ks[x][0] == z[0] or ks[x] == (z[0] - 1, 4)]
        W.append(sum((a + c) / 2 for a, c in zip(v, v[1:])) / (len(v) - 1) if len(v) > 1 and all(v) else v[-1] if v else None)
        mv.append(abs(math.log(v[-1] / v[0])) if len(v) > 1 and v[0] and v[-1] else 0.0)
    for m, (ex, k, kind) in enumerate(ev):
        i0 = next((j for j, d in enumerate(dl) if d >= ex), len(ks))
        end = next((j for j in range(i0, len(ks)) if ks[j][1] == 4), len(ks) - 1)              # 最慢到那之後的第一份年報
        cand = [j for j in range(max(i0 - 3, 0), end + 1) if j >= i0 or _days(dl[j], ex) <= 130]
        if not cand or abs(math.log(k)) < MIN_G:
            continue
        X = [None if S[j] is None else S[j] / math.prod(ev[o][1] for o in range(len(ev)) if o != m and j < pos[o][0]) for j in range(len(ks))]
        i = by_level(X, er, W, mv, math.log(k), cand, pos[m][0])
        if i is not None and (kind != "cut" or i < pos[m][2]):              # 減資多半只加權：年底才減的，那一年的平均本來就接近舊股數，不能當「還沒換」；只收比帳上更早就換的（追溯）
            pos[m][:2] = [i, True]
    for (i, back, _), (ex, k, kind) in zip(pos, ev):
        for j in range(min(i, len(ks))):
            K[j] *= k
        if not back and i < len(ks):
            wy.update({j: i for j in range(i, min(i + 5 - ks[i][1], len(ks)))})
    out: dict = {"eps": {}, "fy": {}, "bv": {}, "k": dict(zip(qe, K))}

    def own(j):                                               # 事件前最近一份看得出來的股數（現在的單位），兩年內
        i = wy[j]
        z = next((x for x in range(i - 1, max(i - 9, -1), -1) if N[x] and x not in wy), None)
        return N[z] / K[z] if z is not None else B[j] / KB[j] if B[j] else None
    for j, z in enumerate(ks):
        e, n1 = cum[z].get("eps"), cum[z].get("n")
        if e is not None:
            sh = own(j) if j in wy and n1 is not None else None
            p = cum[ks[j - 1]] if z[1] > 1 and j and ks[j - 1] == (z[0], z[1] - 1) else None
            if z[1] == 1:
                out["eps"][qe[j]] = round(n1 / sh if sh else e * K[j], 4)
            elif p and p.get("eps") is not None:
                out["eps"][qe[j]] = round((n1 - p["n"]) / sh if sh and p.get("n") is not None else e * K[j] - p["eps"] * K[j - 1], 4)
            if z[1] == 4:
                out["fy"][str(z[0])] = round(n1 / sh if sh else e * K[j], 4)
        if cum[z].get("bv") is not None:
            out["bv"][qe[j]] = round(cum[z]["bv"] * KB[j], 4)
    return out


@store.memo("fsq", "v3isq", "divtw", "v3div", "stkdiv.json", "unitchg.json", "unit_old.json", "fin")
def table() -> dict[str, dict]:
    """有配股、改面額、減資的公司 → {代號: convert() 的結果}；其他公司不在表上（原本的數字就對）。"""
    ev = events()
    cum: dict[str, dict] = {}
    for key, doc in store.load("v3isq"):
        z = (int(key[:4]), int(key[5]))
        for m in ("sii", "otc"):
            for c, v in (doc.get(m) or {}).items():
                if c in ev and v is not None:
                    cum.setdefault(c, {}).setdefault(z, {})["eps"] = v
    for key, doc in store.load("fsq"):
        z = (int(key[:4]), int(key[5]))
        for m in ("sii", "otc"):
            for c, d in (doc.get(f"is_{m}") or {}).items():
                if c in ev:
                    x = cum.setdefault(c, {}).setdefault(z, {})
                    if d.get("eps") is not None:
                        x["eps"] = d["eps"]
                    x["n"] = d.get("nip") if d.get("nip") is not None else d.get("ni")
            for c, d in (doc.get(f"bs_{m}") or {}).items():
                if c in ev:
                    x = cum.setdefault(c, {}).setdefault(z, {})
                    x["bv"], x["eq"] = d.get("bvps"), d.get("eqp") if d.get("eqp") is not None else d.get("eq")
    return {c: convert(cum[c], ev[c]) for c in cum}


def fill(t: dict | None, e: dict[str, float]) -> dict[str, float]:
    """t＝table() 那一家（沒有就不用換；整批算時 table() 只叫一次——每叫一次要檢查幾百個檔有沒有變）。另一個來源的單季每股盈餘（{季底: 值}，公布當時的股數）→ 現在的股數：表上有的用表上的，沒有的（多半是 2012 年以前）乘下一份財報的倍數。"""
    if not t:
        return e
    qs = sorted(t["k"])
    return {q: t["eps"][q] if q in t["eps"] else round(v * next((t["k"][x] for x in qs if x >= q), 1.0), 4) for q, v in e.items()}


def upto(ev: list | None, d: str) -> float:
    """ev＝events() 那一家。d 那天（含）以後的倍數相乘：d 除息的現金股利、d 以前的股價 → 現在的股數。"""
    return math.prod(k for ex, k, _ in ev or [] if ex >= d)
