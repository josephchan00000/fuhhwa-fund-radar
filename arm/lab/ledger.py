"""ETF 部位帳本——籌碼雷達的核心，所有「量／成本／加入日／誰在加碼」都從這裡來。

口徑（每一條都是踩坑後的決定，改之前先讀 wiki/lab/chip-data.md）：

1. **揭露日＝成交日**：data/etf_holdings.json 的 `date` 是「該交易日收盤後的部位」
   （2026-10-14 實證：10/14 01:08 時主動式已是 10-13、被動式仍是 10-12）。
   所以 b 日相對 a 日的股數變化，是在 b 日成交的 → 成本用 b 日均價。
2. **申贖分解**：ETF 有申購時「所有持股等比例增加」，那不是經理人看好。
   每次揭露取共同持股「股數比」的中位數當申贖倍率 f；預期股數＝前日×f，
   實際偏離預期的部分才是「真加減碼」（conv）。被動式的真加減碼＝指數機械調整。
3. **平均成本法**：加碼按當日均價（成交金額÷成交股數；缺則收盤）入帳；減碼按平均成本
   沖銷、記已實現損益。**觀測起點前就持有的部位，成本以首次觀測日均價計**（品質 B），
   觀測期內才建倉者為品質 A。**頁面的「主動成本」只算品質 A**（2026-10-14 使用者：B 的起點價
   不是真實買價、而查遍網路也沒有任何地方公布經理人成本 → 舊部位不計，不假裝知道更早的買價）。
   缺價格那天增加的股數先記為「待補」（pend），下一個有價格的日子按當天均價補入；
   平均成本＝成本÷已入成本股數，待補股數不稀釋它（海外持股常缺首日揭露價）。
4. **公司行動**：減資／股票股利／面額變更會讓股數跳動但不是交易。兩條路徑：
   A. 分割／減資（股數與股價同日反向變動）：|r−1|≥4%、|價比×r−1|<3%，且（≥3 檔一致或 |r−1|≥12%）；
   B. **股票股利入帳（2026-10-14 補）**：配股在除權日後數週才撥入，入帳日股價不動——價格檢查必然落空，
      舊規則會把它當成「所有 ETF 一起真加碼」。判準＝1.003≤r≤1.6、≥3 檔 ETF 的 r 相差 <0.003、
      且占當日同時持有該股 ETF 的 ≥70%。
   C. **官方表上有的（2026-12-23 補，先於 A、B）**：除權日、恢復買賣日與倍數直接用官方明細（build 的 ev）。A、B 要三檔以上 ETF 一致才認得，
      一兩檔持有的配股都被記成加碼（寶雅 8/10 面額一拆十：五檔主動 ETF 各「加碼 9 倍」）；實測 ETF 除權日當天就入帳，不是數週後。
   → 股數與每股成本一起換算、不記交易。
"""
from __future__ import annotations

import math
import statistics
from dataclasses import dataclass, field
from datetime import date

NEW, EXIT, ADD, CUT, HOLD = "new", "exit", "add", "cut", "hold"

SIG_REL = 0.02          # 真加減碼門檻：偏離預期股數 ≥2%
SIG_ABS_TW = 1000       # 且 ≥1 張（台股）；海外以 1 股計
FLOW_MIN_COMMON = 5     # 共同持股少於 5 檔時不估申贖倍率（f=1）
CA_REL = 0.04
CA_PX_TOL = 0.03
CA_WAIT = 5             # 官方表上的除權日前後幾個日曆天以內找 ETF 入帳的那一次


def is_tw(code: str) -> bool:
    return len(code) >= 4 and code[:4].isdigit() and " " not in code


@dataclass
class Pos:
    shares: float = 0.0
    cost: float = 0.0              # 總成本（台股＝新台幣；海外＝原幣）
    realized: float = 0.0
    first: str | None = None       # 本次持有的建倉日（揭露日）
    exact: bool = False            # 建倉日是否在觀測期內（True＝真實；False＝≤觀測起點）
    quality: str = "B"             # 成本品質：A 全程觀測／B 含期初假設
    streak_add: int = 0            # 連續真加碼次數（以該 ETF 揭露序計）
    streak_cut: int = 0
    last_kind: str | None = None
    last_date: str | None = None
    unpriced: int = 0              # 有交易但缺價格的次數（成本不精確）
    u: int = 0                     # 官方的配股、減資、變更面額（build 的 ev）已經換算到第幾件
    pend: float = 0.0              # 缺價格當天增加、還沒入成本的股數：下一個有價格的日子按當天均價補入

    @property
    def priced(self) -> float:
        """已入成本的股數（扣掉缺價格待補的部分）——平均成本的分母。"""
        return max(self.shares - self.pend, 0.0)

    @property
    def avg(self) -> float | None:
        return self.cost / self.priced if self.priced > 0 and self.cost > 0 else None


@dataclass
class Event:
    date: str
    etf: str
    code: str
    kind: str
    s0: float
    s1: float
    conv: float                    # 扣除申贖後的真加減碼（股）
    raw: float                     # 原始股數變化
    price: float | None
    flow: float                    # 該 ETF 當次申贖倍率
    streak: int = 0                # 事件後的連續真加碼（正）／減碼（負）次數


@dataclass
class Ledger:
    pos: dict = field(default_factory=dict)        # (etf, code) -> Pos（含已出清者，shares=0）
    events: list = field(default_factory=list)     # 所有非 HOLD 事件＋HOLD 的 conv 也記（供日序列）
    flows: dict = field(default_factory=dict)      # (etf, date) -> 申贖倍率
    ca: list = field(default_factory=list)         # 公司行動 [(date, code, r)]
    first_obs: dict = field(default_factory=dict)  # etf -> 首次觀測日
    last_obs: dict = field(default_factory=dict)   # etf -> 最新揭露日
    snaps: dict = field(default_factory=dict)      # etf -> [(date, {code: shares})]
    ev: dict = field(default_factory=dict)         # {代號: [(除權日或恢復買賣日, 價格倍數, 股數是不是剛好 1/倍數)]}（官方表）
    daily_cost: dict = field(default_factory=dict) # date -> {(etf, code): (已入成本股數, cost, 品質, 換算到第幾件)}（揭露日當下狀態）

    def left(self, code: str, n: int) -> float:
        """第 n 件以後（還沒換算進帳本的）價格倍數乘起來：每股成本 × 它、股數 ÷ 它＝現在的股數單位。"""
        return math.prod(k for _, k, _ in self.ev.get(code, ())[n:])


def _flow_factor(prev: dict, cur: dict) -> float:
    rs = [cur[c] / prev[c] for c in prev if prev[c] and cur.get(c)]
    if len(rs) < FLOW_MIN_COMMON:
        return 1.0
    f = statistics.median(rs)
    return 1.0 if abs(f - 1) < 0.002 else f


def _kind(s0: float, s1: float, conv: float, code: str) -> str:
    if s0 <= 0 and s1 > 0:
        return NEW
    if s0 > 0 and s1 <= 0:
        return EXIT
    thr = SIG_ABS_TW if is_tw(code) else 1
    if s0 > 0 and abs(conv) / s0 >= SIG_REL and abs(conv) >= thr:
        return ADD if conv > 0 else CUT
    return HOLD


def build(pos_docs: list[tuple[str, dict]], price, *, skip_etfs: set[str] | None = None,
          cal: dict[str, int] | None = None, ev=None) -> Ledger:
    """pos_docs＝store.load("pos")；price(code, date)->(均價, 收盤) 或 None；
    cal＝{交易日: 序號}（判斷相鄰交易日用，可省略）；
    ev(code)->[(除權日或恢復買賣日, 價格倍數 k, 股數是不是剛好 1/k)]（官方表；analyze.Data.unit，可省略）。"""
    skip_etfs = skip_etfs or set()
    L = Ledger()
    # 每檔 ETF 的揭露序列
    for d, doc in pos_docs:
        for etf, ent in (doc.get("etf") or {}).items():
            if etf in skip_etfs:
                continue
            h = {c: float(v[0]) for c, v in (ent.get("h") or {}).items()
                 if v and v[0] is not None and float(v[0]) > 0}
            if h:
                L.snaps.setdefault(etf, []).append((d, h))
    for etf in L.snaps:
        L.snaps[etf].sort()
    if ev:
        L.ev = {c: e for c in sorted({c for seq in L.snaps.values() for _, h in seq for c in h}) if (e := ev(c))}

    def _seen(c: str, d: str) -> int:
        """d（含）以前已經除權、恢復買賣的有幾件。"""
        return sum(1 for x in L.ev.get(c, ()) if x[0] <= d)

    def _credits(etf: str, c: str) -> dict[str, tuple[float, int]]:
        """官方表上的配股、減資、變更面額在哪一次揭露入帳 → {揭露日: (股數要換算的倍數, 換算到第幾件)}。
        除權日前後幾天裡，股數剛好變成那個倍數的那一次（多半是除權日當天，少數早一天或晚一天）；都沒有剛好的＝入帳那天也有買賣，
        算在除權日起第一次股數有動的那一次，換算之後還差的才是真的買賣（元大金 8/19：乘 1.04 再賣剛好 774 張）。
        剛除權、還看不出來＝先不換算（left）。"""
        seq = L.snaps[etf]
        iv = [(a, b, hb[c] / (ha[c] * _flow_factor(ha, hb))) for (a, ha), (b, hb) in zip(seq, seq[1:]) if c in ha and c in hb]
        out: dict[str, tuple[float, int]] = {}
        gap = lambda b, d: (date.fromisoformat(b) - date.fromisoformat(d)).days   # noqa: E731
        # shortcut: 只認已經到的除權日。00410A 固定早一天入帳，除權前一晚會先多記一筆加碼、隔天自己消失。升級：2027 年 6 月除權旺季前，用除權預告表（TWT48U_ALL 的無償配股率）先認
        # shortcut: 退還股款的減資，每股成本沒扣退回的現金；股價十元上下、退款多的會認不出來。升級：有主動 ETF 持有這種股票時（2026-12 只有 0053），改抓減資明細的退款金額
        for n, (d, k, exact) in enumerate(L.ev[c], 1):
            if not any(a < d <= b for a, b, _ in iv):
                continue                                                             # 除權前沒有持有：買進時已經是新的單位
            off = lambda r: abs(math.log(r * k))                                     # noqa: E731, B023
            hit = min((x for x in iv if -CA_WAIT < gap(x[1], d) <= CA_WAIT), key=lambda x: off(x[2]), default=None)
            if not hit or off(hit[2]) > (0.1 * abs(math.log(k)) if exact else 0.15) or abs(hit[2] - 1) < 0.002:
                near = [x for x in iv if x[1] >= d and (x[0] < d or gap(x[1], d) <= CA_WAIT)]
                hit = next((x for x in near if abs(x[2] - 1) >= 0.002), near[0])                       # 那一次股數沒動＝還沒入帳，看下一次
                if (gap(seq[-1][0], d) <= CA_WAIT and off(hit[2]) > abs(math.log(hit[2]))):
                    continue
            q = hit[2] if not exact and off(hit[2]) <= 0.15 else 1 / k               # 退還股款的減資：股數比不等於價格比，用實際的
            out[hit[1]] = (out.get(hit[1], (1.0, 0))[0] * q, n)
        return out

    # 第一遍：收集各 (code, date) 所有同時持有 ETF 的股數比 r（已扣申贖），供跨 ETF 一致性判斷
    ratios: dict[tuple[str, str], list[float]] = {}
    for etf, seq in L.snaps.items():
        for (a, ha), (b, hb) in zip(seq, seq[1:]):
            f = _flow_factor(ha, hb)
            for c in ha:
                if c in hb and ha[c] > 0:
                    ratios.setdefault((c, b), []).append(hb[c] / (ha[c] * f))

    def _is_ca(c: str, a: str, b: str, r: float) -> bool:
        if not is_tw(c):
            return False
        peers = ratios.get((c, b)) or []
        # B. 股票股利入帳：多檔 ETF 同比例增加、股價不必動
        if 1.003 <= r <= 1.6:
            agree = sum(1 for x in peers if abs(x - r) < 0.003)
            if agree >= 3 and agree >= 0.7 * len(peers):
                return True
        if abs(r - 1) < CA_REL:
            return False
        # A. 分割／減資：股價同日反向變動
        pa, pb = price(c, a), price(c, b)
        if not pa or not pb or not pa[1] or not pb[1]:
            return False
        if abs(pb[1] / pa[1] * r - 1) >= CA_PX_TOL:
            return False
        agree = sum(1 for x in peers if abs(x - r) < 0.01)
        if agree >= max(2, 0.7 * len(peers)):
            return True
        # 相鄰交易日股價變動超過 ±10% 漲跌幅＝除權／分割日（單一持有者也成立）
        if cal and a in cal and b in cal and cal[b] - cal[a] == 1 and abs(pb[1] / pa[1] - 1) > 0.105:
            return True
        # 2026-10-14 回測抓到的假陽性：單一 ETF 揭露隔數日、又維持固定權重 → 股數恰好與股價反向，
        # 長得像減資（華邦電 0.847、大聯大 0.879、南電 1.127）——所以不再接受「只有 |r−1|≥12%」
        return False

    # 第二遍：逐 ETF 記帳
    for etf, seq in L.snaps.items():
        d0, h0 = seq[0]
        L.first_obs[etf], L.last_obs[etf] = d0, seq[-1][0]
        for c, s in h0.items():
            p = price(c, d0)
            px = (p[0] or p[1]) if p else None
            P = Pos(shares=s, cost=(s * px) if px else 0.0, first=d0, exact=False,
                    quality="B", last_date=d0, unpriced=0 if px else 1, pend=0.0 if px else s, u=_seen(c, d0))
            L.pos[(etf, c)] = P
        L.daily_cost.setdefault(d0, {}).update(
            {(etf, c): (L.pos[(etf, c)].priced, L.pos[(etf, c)].cost, "B", L.pos[(etf, c)].u) for c in h0})
        got = {c: _credits(etf, c) for c in L.ev if any(c in h for _, h in seq)}
        for (a, ha), (b, hb) in zip(seq, seq[1:]):
            f = _flow_factor(ha, hb)
            L.flows[(etf, b)] = f
            for c in set(ha) | set(hb):
                s0, s1 = ha.get(c, 0.0), hb.get(c, 0.0)
                P = L.pos.get((etf, c))
                if P is None:
                    P = L.pos[(etf, c)] = Pos()
                if s0 <= 0:
                    P.u = _seen(c, b)
                if s0 > 0 and s1 > 0:
                    r = s1 / (s0 * f)
                    q, n = got.get(c, {}).get(b, (None, 0))
                    P.u = max(P.u, n)
                    if q is None and abs(r - 1) >= 0.003 and _is_ca(c, a, b, r):
                        q = r
                    if q is not None:
                        L.ca.append((b, c, round(q, 4)))
                        P.shares *= q                        # 股數換算、總成本不變
                        P.pend *= q
                        s0 = s0 * q
                expected = s0 * f
                conv = s1 - expected
                raw = s1 - s0
                p = price(c, b)
                px = (p[0] or p[1]) if p else None
                # 已經除權、配股還沒入帳（或早一天入帳）：股數和當天的股價不同單位：
                # 成交價先換成股數的單位，事件的股數換成當天的單位
                w = L.left(c, _seen(c, b)) / L.left(c, P.u) if c in L.ev else 1.0
                kind = _kind(s0 * w, s1 * w, conv * w, c)
                pday, px = px, px * w if px else px
                # —— 缺價格待補的股數：今天有價格就按今天均價補入成本
                #    （2026-10-14 海外持股常缺首日揭露價，舊版把它們當 0 元入帳 → 平均成本被稀釋）
                if px and P.pend > 0 and P.shares > 0:
                    P.cost += P.pend * px
                    P.pend = 0.0
                # —— 記帳
                if raw > 0:
                    if px:
                        P.cost += raw * px
                    else:
                        P.unpriced += 1
                        P.pend += raw
                    P.shares += raw
                elif raw < 0 and P.shares > 0:
                    sold = min(-raw, P.shares)
                    frac = sold / P.shares                   # 依比例賣出：平均成本不變
                    avg = P.avg
                    out = P.cost * frac
                    if px and avg:
                        P.realized += sold * (1 - P.pend / P.shares) * (px - avg)
                    P.cost -= out
                    P.pend -= P.pend * frac
                    P.shares -= sold
                if kind == NEW:
                    P.first, P.exact, P.quality = b, True, "A"
                    P.shares, P.cost = s1, (s1 * px if px else 0.0)
                    P.pend = 0.0 if px else s1
                    P.streak_add, P.streak_cut = 1, 0
                elif kind == EXIT:
                    P.shares, P.cost, P.pend = 0.0, 0.0, 0.0
                    P.streak_add, P.streak_cut = 0, 0
                elif kind == ADD:
                    P.streak_add += 1
                    P.streak_cut = 0
                elif kind == CUT:
                    P.streak_cut += 1
                    P.streak_add = 0
                else:
                    P.streak_add = P.streak_cut = 0
                if kind != HOLD:
                    P.last_kind, P.last_date = kind, b
                if kind != HOLD or abs(conv) > 0:
                    L.events.append(Event(b, etf, c, kind, s0 * w, s1 * w, conv * w, raw * w, pday, f,
                                          P.streak_add if P.streak_add else -P.streak_cut))
            L.daily_cost.setdefault(b, {}).update(
                {(etf, c): (L.pos[(etf, c)].priced, L.pos[(etf, c)].cost, L.pos[(etf, c)].quality, L.pos[(etf, c)].u)
                 for c in set(ha) | set(hb) if (etf, c) in L.pos})
    return L
