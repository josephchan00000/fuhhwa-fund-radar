"""每股盈餘、每股淨值、現金股利 → 換成「現在的股數」（docs 沒有獨立規格；說明在 wiki/lab/company.md「每股數字的股數單位」）。

公開資訊觀測站的每股盈餘是「當年累計」，單季＝累計相減。年中配股、改面額之後，公司把當年累計改成新股數算，相減就把兩種股數混在一起：
緯穎 2026 第三季 152.0（舊股數、上半年）→ 94.0（新股數、前三季），相減＝ −62.34，實際約 +43。
哪一份財報開始用新股數，各家不一樣（期限前三、四週才除權的多半要到下一份；退還現金的減資不追溯，只加權）→ 看那一家的
「淨利 ÷ 每股盈餘」在哪一份跳了一個配股倍數，看不出來才照日期。

倍數 k＝舊股數 ÷ 新股數（和股價的換算同方向）：配股 10% → 1/1.1；面額 10 元改 1 元 → 0.1；減資一半 → 2。
"""
from __future__ import annotations

import math
from datetime import date

from . import store

QEND = {1: "03-31", 2: "06-30", 3: "09-30", 4: "12-31"}
NEAR = 45            # 除權日離期限幾天以內，才考慮「前一份就換了」「下一份才換」
NEAR_CUT = 100       # 減資：帳上在減資基準日就換了，恢復買賣最慢隔三個月（虹光 2380：3/31 就換、6/29 才恢復）


def _ql(k: tuple) -> str:
    return f"{k[0]}-{QEND[k[1]]}"


def _days(a: str, b: str) -> int:
    return (date.fromisoformat(b) - date.fromisoformat(a)).days


def cut_ratio(b: float, ref: float, sh: tuple | None) -> float:
    """減資的股數倍數：彌補虧損＝參考價 ÷ 停牌前收盤；退還現金（每股退 10 元 × 減資比）的參考價少了退回的錢，要另外算。
    兩種哪一個對，看前後的發行股數；沒有股數就當彌補虧損。"""
    f = ref / b
    if not sh or not sh[0] or not sh[1] or ref <= 10 or b >= ref:
        return f
    r = (ref - b) / (ref - 10)                 # ref＝(b − 10r) ÷ (1 − r)
    k = 1 / (1 - r) if 0 < r < 0.95 else f
    x = sh[0] / sh[1]
    return k if abs(math.log(x / k)) < abs(math.log(x / f)) else f


def _sh_around(mp: dict, ex: str) -> tuple | None:
    """恢復買賣日前後的月底發行股數：前＝兩個月前（停牌前），後＝當月底或之後第一個。"""
    ys = sorted(mp)
    a = [y for y in ys if y < ex[:7]]
    z = [y for y in ys if y >= ex[:7]]
    if not a or not z:
        return None
    return mp[a[-2] if len(a) > 1 else a[-1]][1], mp[z[0]][1]


# shortcut: 減資、改面額只有 2026-06 以後的官方表（unitchg），更早的不換。升級：要重跑用到 EPS 的長期研究時，補 2013 年起的表
@store.memo("divtw", "v3div", "stkdiv.json", "unitchg.json", "fin")
def events() -> dict[str, list[tuple]]:
    """{代號: [(日期, k, 'stk'|'par'|'cut')]}：配股（2013 年起）、改面額與減資（官方表 2026-06 起）。"""
    from . import company, eqfacts
    from . import packtest as PT
    out: dict[str, list] = {}
    tw, tp, _ = eqfacts._ex_tables()
    off = {(c, d): k for c, v in PT.share_events().items() for d, _, k in v}
    for c in set(tw) | set(tp):
        for d, x, _ in eqfacts.stock_events(c):
            k = off.get((c, d))
            k = k if k is not None else 1 / x if x else None
            if k and abs(k - 1) > 0.0005:
                out.setdefault(c, []).append((d, k, "stk"))
    mp = company.month_px()
    for d, c, b, ref, kind in (store.read_json("unitchg.json", {}) or {}).get("rows") or []:
        if b and ref:
            out.setdefault(c, []).append((d, ref / b, "par") if kind in (1, 3) else
                                         (d, cut_ratio(b, ref, _sh_around(mp.get(c) or {}, d)), "cut"))
    return {c: sorted(v) for c, v in out.items()}


def locate(days: list[str], N: list, ex: str, k: float, *, cut: bool = False, weigh: bool = False) -> tuple[int, bool] | None:
    """→ (第幾份開始用新股數, 是不是追溯)；看不出來＝None。days＝每一份的日期（期限或季底）；N＝每一份的股數（淨利 ÷ 每股盈餘，
    或權益 ÷ 每股淨值），算不出＝None；weigh＝可能沒追溯、只加權。"""
    i = next((j for j, d in enumerate(days) if d >= ex), len(days))
    g = -math.log(k)

    def r(j):
        return math.log(N[j] / N[j - 1]) if 0 < j < len(N) and N[j] and N[j - 1] else None
    opt = [(i, True)]
    opt += [(j, True) for j in (i - 1, i - 2) if j >= 0 and _days(days[j], ex) <= (NEAR_CUT if cut else NEAR)]
    if i < len(days) and _days(ex, days[i]) <= NEAR:
        opt.append((i + 1, True))
    if weigh:
        opt.append((i, False))
    js = [j for j in {o[0] for o in opt} if r(j) is not None]
    need = {o[0] for o in opt if o[0] < len(days)}
    if abs(g) >= 0.02 and js and len(js) == len(need):       # 每個候選的位置都看得到才比；差不多就照日期（min 取最前面的）
        def cost(o):
            return sum(abs(r(j) - (g if o[1] and j == o[0] else 0)) for j in js)
        best = min(opt, key=lambda o: (round(cost(o), 3), opt.index(o)))
        if best[0] < len(days) or best == opt[0]:
            return best
    return None


def by_date(days: list[str], ex: str) -> int:
    """看不出來就照日期：期限前兩週內才除權 → 那一份多半已經送出去了，下一份才換。"""
    i = next((j for j, d in enumerate(days) if d >= ex), len(days))
    return i + 1 if i < len(days) and _days(ex, days[i]) < 15 else i


def convert(cum: dict, ev: list[tuple]) -> dict:
    """cum＝{(年, 季): {"eps": 當年累計, "n": 當年累計淨利, "bv": 每股淨值, "eq": 權益}} → 現在股數的
    {"eps": {季底: 單季}, "fy": {年: 全年}, "bv": {季底: 每股淨值}, "k": {季底: 那一份財報的倍數}}。"""
    from . import packtest as PT
    ks = sorted(cum)
    dl, qe = [PT.deadline(_ql(k)) for k in ks], [_ql(k) for k in ks]

    def ratio(a, b, lo):
        return a / b if a and b and abs(b) >= lo and a * b > 0 else None
    B = [ratio(cum[k].get("eq"), cum[k].get("bv"), 1.0) for k in ks]
    K, KB, wy = [1.0] * len(ks), [1.0] * len(ks), set()
    for ex, k, kind in ev:
        cut = kind == "cut"
        lo = max(0.03, 0.02 / abs(math.log(k)))               # 每股盈餘太小，四捨五入的誤差就比配股還大 → 不拿來判斷
        S = [ratio(cum[z].get("n"), cum[z].get("eps"), lo) for z in ks]
        b = locate(qe, B, ex, k, cut=cut)
        b = b[0] if b else next((j for j, d in enumerate(qe) if d >= ex), len(qe))
        for j in range(min(b, len(ks))):
            KB[j] *= k
        i, back = locate(dl, S, ex, k, cut=cut, weigh=cut) or (min(b, by_date(dl, ex)) if cut else by_date(dl, ex), False)
        for j in range(min(i, len(ks))):
            K[j] *= k
        if not back and i < len(ks):
            wy.update(range(i, i + 5 - ks[i][1]))             # 沒追溯（這一份到年底的累計都是加權平均）或看不出來：不用相減的
            if ks[i][1] > 1 and _days(dl[i - 1], ex) <= NEAR:
                wy.add(i - 1)
    out: dict = {"eps": {}, "fy": {}, "bv": {}, "k": dict(zip(qe, K))}
    for j, z in enumerate(ks):
        e = cum[z].get("eps")
        if e is not None:
            if z[1] == 1:
                out["eps"][qe[j]] = round(e * K[j], 4)
            elif j and ks[j - 1] == (z[0], z[1] - 1) and cum[ks[j - 1]].get("eps") is not None:
                p = cum[ks[j - 1]]
                n1, n0 = cum[z].get("n"), p.get("n")
                out["eps"][qe[j]] = round((n1 - n0) / B[j] * KB[j] if j in wy and B[j] and n1 is not None and n0 is not None
                                          else e * K[j] - p["eps"] * K[j - 1], 4)       # 單季淨利 ÷ 季底股數
            if z[1] == 4:
                out["fy"][str(z[0])] = round(e * K[j], 4)
        if cum[z].get("bv") is not None:
            out["bv"][qe[j]] = round(cum[z]["bv"] * KB[j], 4)
    return out


@store.memo("fsq", "v3isq", "divtw", "v3div", "stkdiv.json", "unitchg.json", "fin")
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
