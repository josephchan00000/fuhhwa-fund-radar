"""高風險數字事實核對（2026-07-20 使用者指示：數字必須確保正確）。

從新聞報告抽出「可被官方資料驗證」的高風險數字，與證交所（TWSE）／期交所（TAIFEX）
官方 API 比對：
  · 加權指數收盤價／漲跌點數（TWSE FMTQIK）
  · 三大法人合計買賣超金額、外資（及陸資）買賣超金額（TWSE BFI82U）
  · 外資臺股期貨(TX)多空淨額口數（TAIFEX 官方下載端點）

設計原則（務必維持）：
  1. **絕不誤殺**：官方資料抓不到（本 Claude 容器 proxy 會擋 twse/taifex——正常）、
     解析不了、日期對不上 → 一律 ⚪ skip，只有「官方值確實可得且超出容差」才 🔴。
  2. 句內日期錨定：數字所在句若含「M/D」日期（如 7/17 收 42,671），以該日期查官方值；
     無日期則不猜、跳過（報告常跨日引用，猜日期會誤殺）。
  3. 容差：口數 max(2%, 200 口)；金額 max(2%, 3 億)；指數點位 0.15%；漲跌點數 0.5%＋2 點。
  4. 純標準庫（urllib），經 arm.http 的逾時保護；單次請求 timeout 短（12s），失敗即 skip。
"""
from __future__ import annotations

import json
import re
import urllib.request
from dataclasses import dataclass, field
from datetime import date

from . import clock

_TIMEOUT = 12
_UA = {"User-Agent": "Mozilla/5.0 (factcheck; fuhhwa-fund-radar)"}


# ── 官方資料層（每源獨立降級；回 None＝不可得） ─────────────────────────

def _get_json(url: str) -> dict | list | None:
    try:
        req = urllib.request.Request(url, headers=_UA)
        with urllib.request.urlopen(req, timeout=_TIMEOUT) as r:
            return json.loads(r.read().decode("utf-8"))
    except Exception:
        return None


def twse_index_close(d: date) -> tuple[float, float] | None:
    """TWSE FMTQIK（市場成交資訊，月表）→ (加權收盤, 漲跌點數)。民國年日期比對。"""
    doc = _get_json(f"https://www.twse.com.tw/rwd/zh/afterTrading/FMTQIK"
                    f"?date={d:%Y%m%d}&response=json")
    if not isinstance(doc, dict) or doc.get("stat") != "OK":
        return None
    want = f"{d.year - 1911}/{d.month:02d}/{d.day:02d}"
    for row in doc.get("data") or []:
        try:
            if str(row[0]).strip() == want:
                close = float(str(row[4]).replace(",", ""))
                chg = float(str(row[5]).replace(",", ""))
                return close, chg
        except Exception:
            continue
    return None


def twse_inst_flows(d: date) -> dict | None:
    """TWSE BFI82U（三大法人買賣金額統計）→ {'total': 合計買賣差(億), 'foreign': 外資及陸資(億)}。
    官方單位為元；轉億元。"""
    doc = _get_json(f"https://www.twse.com.tw/rwd/zh/fund/BFI82U"
                    f"?type=day&dayDate={d:%Y%m%d}&response=json")
    if not isinstance(doc, dict) or doc.get("stat") != "OK":
        return None
    out: dict[str, float] = {}
    try:
        for row in doc.get("data") or []:
            name = str(row[0])
            diff_e8 = float(str(row[3]).replace(",", "")) / 1e8
            # 外資列名為「外資及陸資(不含外資自營商)」——本身含「自營」字樣，用「自營 not in」
            # 會誤殺整列（macrochips 同坑已修，這裡一直漏著 → inst_foreign 永遠 ⚪ 沒在核）。
            # 以獨有的「陸資」二字辨識；「外資自營商」列不含「陸資」→ 不誤收。
            if "陸資" in name:
                out["foreign"] = out.get("foreign", 0.0) + diff_e8
            if name.strip() == "合計":
                out["total"] = diff_e8
        return out or None
    except Exception:
        return None


_US_IDX_SYM = {"sox": "^SOX", "ndq": "^IXIC", "spx": "^GSPC", "dji": "^DJI"}


def _adjacent_session(prev: date, cur: date) -> bool:
    """prev 是否確為 cur 的「前一個交易日」——日變動% 只在相鄰時才算。

    2026-07-28 踩坑：Yahoo 日線偶爾漏棒（當日 ^IXIC/^SOX 都缺 07/24 那根），
    原本無條件拿「序列前一筆」硬算，日變動就靜默變成**多日累計**，把正確的單日
    漲跌誤判成 🔴——實例：費半單日 −2.23% 被判成官方 −6.39%（實為 07/24 −4.25%
    與 07/27 −2.23% 的兩日累計）、那指單日 −0.18% 被判成 −0.82%。

    只承認「連續平日」與「週五→週一」。跨假日（如週五→週二）與漏棒在日期上
    無法區分，一律回 False，讓上層走既有的 ⚪「無前日收盤可算漲跌%」誠實跳過
    ——寧可少驗幾天，也不可對正確數字發假警報（設計原則 1「絕不誤殺」）。
    """
    gap = (cur - prev).days
    if gap == 1:                                          # 一般平日相鄰
        return True
    return gap == 3 and prev.weekday() == 4 and cur.weekday() == 0   # 週五 → 週一


def yahoo_index_series(key: str) -> dict[str, tuple[float, float | None]] | None:
    """Yahoo 圖表 API（CI 可達）→ {iso日期: (收盤, 當日漲跌%)}。
    2026-07-22 新增：費半等美股指數收盤點位媒體少登，查證代理連三日出錯
    （週跌幅誤植／誤引盤中快照／同日兩報 3.7% vs 5.21% 矛盾）——改由官方序列程式化驗證。"""
    import urllib.parse

    from .yahoobar import fill_last
    sym = _US_IDX_SYM.get(key)
    if not sym:
        return None
    doc = _get_json("https://query1.finance.yahoo.com/v8/finance/chart/"
                    f"{urllib.parse.quote(sym)}?range=1mo&interval=1d")
    try:
        res = fill_last(doc["chart"]["result"][0])
        ts = res["timestamp"]
        closes = res["indicators"]["quote"][0]["close"]
    except Exception:
        return None
    from .clock import bar_day
    day = bar_day(res.get("meta") or {}, 0)
    out: dict[str, tuple[float, float | None]] = {}
    prev: tuple[date, float] | None = None
    for t, c in zip(ts, closes):
        if c is None:
            continue
        d = day(t)
        chg = (c / prev[1] - 1) * 100 if prev and _adjacent_session(prev[0], d) else None
        out[d.isoformat()] = (float(c), chg)
        prev = (d, float(c))
    return out or None


def taifex_tx_foreign_net(d: date) -> float | None:
    """期交所「三大法人—區分各期貨契約」臺股期貨(TX) 外資多空淨額口數（空方為負）。

    共用 arm.macrochips 的韌性抓取＋口徑鎖定（多參數變體、逐日兜底、只認臺股期貨大台列）——
    2026-07-29 檢討：此處與 macrochips 曾各留一份解析，單一參數組合失效時兩邊同時靜默回 None，
    數字核對只顯示 ⚪「官方不可得」而看不出原因。單一實作＝一次修好、兩邊同時受惠。"""
    from . import macrochips                                # 延遲載入：避免模組互相 import
    got = macrochips._taifex_tx_foreign(d, d, now_hour=23)
    return got.get(d.isoformat())


# ── 報告端抽取（句內日期錨定；抽不到日期＝不檢查） ────────────────────────

@dataclass
class Claim:
    kind: str          # index_close / index_chg / inst_total / inst_foreign / tx_net
    value: float       # 報告聲稱值（正規化：金額→億、口數→口、點位→點）
    day: date
    sentence: str = ""
    qual: str = ""                                    # 「逾／近／約」限定詞——寬容差比對
    alts: list[float] = field(default_factory=list)   # 同句其他候選值（增量/前日值等）——
                                                      # 任一與官方相符即 🟢（CI 首輪實測：
                                                      # 「再增 1,736 口、升至 86,189 口」抓到
                                                      # 增量誤判 🔴，防同型誤殺）
    sign: int = 0                                     # 報告寫的方向：1＝買超／漲、−1＝賣超／跌／淨空、0＝看不出來


@dataclass
class Finding:
    status: str        # 🟢 / 🔴 / ⚪
    claim: Claim | None
    official: float | None = None
    note: str = ""


_DATE = re.compile(r"(\d{1,2})/(\d{1,2})")


def _sent_date(sent: str, year: int, upto: date | None = None) -> date | None:
    """句子裡第一個日期；upto＝報告那天，比它晚的是預告（「…11/18 結算（經濟日報，11/16」拿 11/18 的官方值對，2026-11-17 假 🔴），看下一個；
    一月的報告寫 12/31＝去年。"""
    for m in _DATE.finditer(sent):
        for y in (year, year - 1) if upto else (year,):
            try:
                d = date(y, int(m.group(1)), int(m.group(2)))
            except ValueError:
                continue
            if not upto or 0 <= (upto - d).days <= 90:
                return d
    return None


def _num(s: str) -> float:
    return float(s.replace(",", ""))


_US_IDX_PAT = {"sox": r"費半|費城半導體|SOX(?!X)", "ndq": r"(?:那斯達克|那指|Nasdaq)(?![ -]?100)",
               "spx": r"標普(?!降評|調降|調升|評|全球)|S&P ?500", "dji": r"道瓊"}

# 不是「那一天的漲跌」：幾天、幾週、整月的累計（2026-12-23：美股指數核對從 8/3 起因為報告的日期行改了寫法沒在跑，
# 接回來時拿 8/3 以來的報告重放，453 項有 57 項誤判，全是這幾類寫法加別的日期、成分股漲幅）
_SPAN = r"單週|全週|一週|上週|本週|前一週|當週|累計|合計|[兩二三四五\d]\s*[天日](?:漲|跌|累|合|大)|個交易日|\d{1,2} ?月(?!\s*\d)|今年|年初|前波"
_WD = "一二三四五六日"


def _other_day(before: str, sent_before: str, day: date) -> bool:
    """這個數字前面最近寫的日期（同一行）或星期（同一句）不是報告對應的那一天。"""
    ds = re.findall(r"(?<![\d/])(\d{1,2})(?:/|\s*月\s*)(\d{1,2})(?![\d/%])", before)
    ds = [(int(a), int(b)) for a, b in ds if 1 <= int(a) <= 12 and 1 <= int(b) <= 31]
    if ds and ds[-1] != (day.month, day.day):
        return True
    wd = re.findall(r"(?:週|星期)([一二三四五六日])", sent_before)
    return bool(wd) and _WD.index(wd[-1]) != day.weekday()

# 非現貨口徑（期貨／夜盤／盤前後）——數字對的是期貨或延長時段，拿日線現貨驗必誤判。
# 2026-07-27 起硬化：兩天內兩度誤殺（費半週跌幅、那指 100 期貨 +1.2%）。
_NON_SPOT = r"期貨|期指|夜盤|盤前|盤後"

# 盤中口徑（開盤／盤中最低／一度重挫）不是收盤漲跌，拿日線收盤驗必假 🔴。
# 2026-09-01 誤判：台股報「8/31 開盤 46,224.69 點、下跌 106.76 點」被抽成當日
# index_chg，官方收盤 -202.98 → 🔴；報告本身沒寫錯（標題已寫「終場跌 202 點」），
# 是抽取器少了脈絡排除——同型於美股 chg 早就有的 intraday 防呆，只是台股沒接上。
_INTRADAY = r"盤初|盤中|早盤|日盤|殺盤|一度|最[高低]|開盤|開低|開高"


def extract_us_index_claims(text: str, session_day: date) -> list[Claim]:
    """美股指數（費半／那指／標普／道瓊）漲跌%與收盤點位——句內常無日期，
    以報告「對應交易日」為錨。kind＝us_{key}_chg / us_{key}_close。
    CI 首輪誤判硬化（2026-07-22）：①含 markdown 連結的句子整句跳過（URL 數字與
    連結標題如「Nasdaq 100 Tops 29,000」是最大雜訊源）；②同句多指數各自以
    「指數名後 60 字視窗、遇下一個指數名截斷」定位，防個股漲幅／他指數錯掛；
    ③點位限 4,000–99,999 量級；④「逾／近／約」限定詞記入 qual、比對時放寬。"""
    claims: list[Claim] = []
    line = ""
    for sent in re.split(r"(?<=[。；\n])", text or ""):
        head, line = line, "" if sent.endswith("\n") else line + sent      # head＝同一行前面的句子（日期常寫在行首）
        sent = sent.rstrip("。；\n")
        if "](" in sent or re.search(r"棄用|排除|不列|未採用", sent):         # 參考連結句：URL/標題數字不可當行情；說明哪個數字沒用的句子
            continue
        occs = []
        for key, pat in _US_IDX_PAT.items():
            for m in re.finditer(pat, sent):
                occs.append((m.end(), key))
        # 累計／區間跌幅句（自 X 高點跌逾 N%、進技術性熊市、自波段高點回落）≠ 單日漲跌，
        # 整句不抽 chg（07-24 誤殺：SOX「自 6/22 高點跌逾 20%」被當日變動）
        drawdown = bool(re.search(r"高點|波段|技術性熊市|熊市|自 ?\d{1,2}[/月]", sent))
        occs.sort()
        for i, (pos, key) in enumerate(occs):
            end = occs[i + 1][0] - 8 if i + 1 < len(occs) else pos + 60
            win = sent[pos:max(pos, end)][:60]
            num = re.search(r"[\d.,]{3,}\s*(?:%|點)|(?<=[漲跌挫])\s*\**[\d.]+", win)
            seen = sent[:pos + (num.start() if num else 0)]        # 到數字為止：「費半 11/27 收 9,186.71 點」的日期在指數名後面
            src = re.search(r"20\d\d/(\d\d)/(\d\d)", sent) if sent.startswith("###") else None      # 卡片標題：來源日期早於那個交易日＝重收的舊聞
            if _other_day(head + seen, seen, session_day) or src and src[0] < f"{session_day:%Y/%m/%d}":
                continue
            m = re.search(r"^[^%]{0,25}?(?:(大漲|上漲|收漲|漲|反彈)|重挫|大跌|下跌|收跌|跌|挫)"
                          r"\s*(逾|近|約)?\s*([\d.]+)\s*%", win)
            # 盤中/個股口徑非收盤指數漲跌，不可拿日線驗（07-23/24 誤殺修正）：
            # ①盤中詞（盤初/盤中/早盤/日盤/殺盤/一度/最高低）②視窗內先出現個股名（英特爾/AMD…）
            # ③期貨／夜盤等非現貨口徑（07-27 誤殺：「那指 100 期貨漲 1.2%」被當那指現貨日變動）
            intraday = re.search(rf"{_INTRADAY}|{_NON_SPOT}",
                                 win[:m.end(3)]) if m else None
            stock = re.search(r"英特爾|Intel|AMD|超微|輝達|NVIDIA|美光|Micron|台積|蘋果|Apple|"
                              r"特斯拉|Tesla|Alphabet|Meta|微軟|成分股|類股|[，、]\s*\*\*[^*\d]{2,12}(?:漲|跌)", win[:m.end(3)]) if m else None
            span = m and re.search(_SPAN, sent[:pos] + win[:m.end(3)])
            if m and not drawdown and not intraday and not stock and not span:
                claims.append(Claim(f"us_{key}_chg", float(m.group(3)), session_day,
                                    sent.strip()[:160], qual=m.group(2) or "", sign=1 if m.group(1) else -1))
            m = re.search(r"(?<!前)收[^0-9%]{0,10}([\d,]{5,}(?:\.\d+)?)", win)
            # 「收盤高點／低點」是歷史高低點、不是本日收盤（2026-07-31 誤殺：SOX
            # 「自 6 月 22 日歷史收盤高點 14,634.72 回落逾 20%」被當成 07/31 收盤，
            # 官方 11,311.08 → 假 🔴）。同型於上方 drawdown 對 chg 的防呆，但這裡不用
            # 整句 drawdown 判定——「自高點回落…，收 11,311.08」的真收盤仍要驗得到，
            # 故只看「收」與數字之間是否夾著高低點字樣。
            if m and re.search(r"高點|低點|新高|新低",
                               m.group(0)[:m.start(1) - m.start()]):
                m = None
            if m and not re.search(_NON_SPOT, win[:m.start()]):   # 期貨/夜盤收盤價非現貨收盤
                v = _num(m.group(1))
                if v and 4000 <= v <= 99999:
                    claims.append(Claim(f"us_{key}_close", v, session_day,
                                        sent.strip()[:160], alts=[v]))
    return claims


def _flow(who: str, gap: int, sent: str):
    """「誰 買超／賣超 X 億」→ match（1＝買超或賣超、2＝數字）。「能否降至 500 億以下」這種門檻、條件句不是聲明，不抽。"""
    m = re.search(who + rf"[^0-9]{{0,{gap}}}(買賣超|買超|賣超)([^0-9]{{0,8}})([\d,]+\.?\d*)\s*億元?(以下|以上|以內|之內)?", sent)
    if not m or m.group(4) or re.search(r"能否|是否|若|一旦|如果", m.group(0)):
        return None
    return re.search(r"(買賣超|買超|賣超)[^0-9]{0,8}([\d,]+\.?\d*)\s*億", m.group(0)[m.start(1) - m.start():])


def _side(m) -> int:
    return {"買超": 1, "賣超": -1}.get(m.group(1), 0)              # 「買賣超 X 億」看不出方向


def extract_claims(text: str, year: int | None = None, upto: date | None = None) -> list[Claim]:
    """逐句抽高風險數字；只收「句內有日期」者（跨日引用防誤殺）。"""
    year = year or clock.today_tw().year
    claims: list[Claim] = []
    for sent in re.split(r"[。；\n]", text or ""):
        # 先剝掉 markdown 連結（2026-08-05 踩坑）：「參考連結」列的**媒體標題**會被當成
        # 本報告的聲明抽出（鉅亨標題「三大法人買超1.09億元」被抽成 claim），日期還從
        # URL 片段誤配（newtalk.tw/…/2026-08-04/1051304 被 _sent_date 撈成「04/10」），
        # 拿 4/10 的官方值對 8/4 的媒體標題 → 假 🔴。連結標題是引用、URL 是雜訊，都不是聲明。
        sent = re.sub(r"\[[^\]]*\]\([^)]*\)", " ", sent)
        d = _sent_date(sent, year, upto)
        if not d:
            continue
        # 期貨／夜盤句（台指期夜盤收 X、期指盤前）非加權現貨收盤，整句不抽點位與漲跌點
        non_spot = bool(re.search(_NON_SPOT, sent))
        m = re.search(r"(?:加權(?:指數)?|台股)[^收。\n]{0,14}收(?:盤|約)?[^0-9%]{0,8}([\d,]+\.\d+)", sent)
        if m and _num(m.group(1)) > 5000 and not non_spot:
            claims.append(Claim("index_close", _num(m.group(1)), d, sent.strip()))
        # 美股句（含道瓊/那指/標普/費半）不可被台股加權 index_chg 撈走
        # （07-24 誤殺：「道瓊下跌 506.93 點」被當加權漲跌點）
        us_ctx = re.search(r"道瓊|那斯達克|那指|標普|費半|S&P|Nasdaq|Dow", sent)
        # 同句可能先寫盤中、後寫終場（「盤中一度重挫 881 點，終場下跌 202.98 點」），
        # 故逐個匹配、跳過盤中口徑者，取第一個真正的收盤漲跌點。
        for m in re.finditer(r"(?:加權|台股|大盤)?[^0-9%]{0,6}(?:下跌|大跌|(漲|上漲))\s*([\d,]+\.?\d*)\s*點", sent):
            if _num(m.group(2)) < 100 or us_ctx or non_spot:  # 小波動不核對（口語四捨五入多）
                continue
            # 判定窗口延到數字前（含匹配自身的「終場下跌」前置字），否則「，終場」
            # 會被 regex 的前置 [^0-9%]{0,6} 吃進 m.group(0)，豁免詞就看不到了。
            near = sent[max(0, m.start() - 16):m.start(2)]
            if re.search(_INTRADAY, near) and not re.search(r"終場|收盤|收紅|收黑", near):
                continue
            claims.append(Claim("index_chg", _num(m.group(2)), d, sent.strip(), sign=1 if m.group(1) else -1))
            break
        m = _flow(r"三大法人", 15, sent)
        if m:
            claims.append(Claim("inst_total", _num(m.group(2)), d, sent.strip(), sign=_side(m)))
        # 「外資自營商」是 BFI82U 另一個獨立列——比對基準是「外資及陸資(不含外資自營商)」，
        # 把「外資自營商買超 X 億」抽成 inst_foreign 必然對不上（2026-08-05 差點踩到）
        m = _flow(r"外資(?!自營商)", 20, sent)
        if m and "累計" not in sent and "單週" not in sent and "上週" not in sent:
            claims.append(Claim("inst_foreign", _num(m.group(2)), d, sent.strip(), sign=_side(m)))
        if "淨空單" in sent and "淨多單" not in sent:        # 「由淨空單轉為淨多單 X 口」看不出 X 是哪一邊，不抽
            vals = [_num(v) for v in re.findall(r"([\d,]{4,})\s*口", sent)]
            if vals:
                claims.append(Claim("tx_net", max(vals), d, sent.strip(), alts=vals, sign=-1))
    return claims


# ── 比對 ─────────────────────────────────────────────────────────

def _tol_ok(kind: str, claimed: float, official: float) -> bool:
    a, b = abs(claimed), abs(official)
    if kind == "index_close":
        return abs(a - b) <= b * 0.0015
    if kind == "index_chg":
        return abs(a - b) <= b * 0.005 + 2
    if kind in ("inst_total", "inst_foreign"):
        return abs(a - b) <= max(b * 0.02, 3)
    if kind == "tx_net":
        return abs(a - b) <= max(b * 0.02, 200)
    if kind.startswith("us_") and kind.endswith("_chg"):
        return abs(a - b) <= 0.15                        # 漲跌% 絕對容差（四捨五入口徑差）
    if kind.startswith("us_") and kind.endswith("_close"):
        return abs(a - b) <= b * 0.003
    return True


_FLAT = {"index_chg": 5, "inst_total": 3, "inst_foreign": 3, "tx_net": 200}      # 官方值這麼小：方向不核對


def _wrong_way(c: Claim, official: float) -> bool:
    """數字對、方向反了：官方賣超寫成買超、跌寫成漲（2026-12-23 以前只比大小，都會判 🟢）。"""
    return bool(c.sign) and abs(official) > _FLAT.get(c.kind, 0.15) and c.sign * official < 0


def _best(c: Claim, official: float) -> float:
    """同句多候選值取「最接近官方」者比對——任一相符即算相符（防增量/前日值誤殺）。"""
    cands = c.alts or [c.value]
    return min(cands, key=lambda v: abs(abs(v) - abs(official)))


def _judge(c: Claim, official: float, ok: bool | None = None) -> Finding:
    ok = _tol_ok(c.kind, _best(c, official), official) if ok is None else ok
    if ok and _wrong_way(c, official):
        return Finding("🔴", c, official, note="數字對、方向相反")
    return Finding("🟢" if ok else "🔴", c, official)


def check_claims(claims: list[Claim], fetchers: dict | None = None) -> list[Finding]:
    """逐項與官方值比對。fetchers 可注入（測試用）；官方不可得→⚪。"""
    f = {"index": twse_index_close, "flows": twse_inst_flows, "tx": taifex_tx_foreign_net,
         "us": yahoo_index_series, **(fetchers or {})}
    idx_cache: dict[date, tuple | None] = {}
    flow_cache: dict[date, dict | None] = {}
    tx_cache: dict[date, float | None] = {}
    us_cache: dict[str, dict | None] = {}
    out: list[Finding] = []
    for c in claims:
        if c.kind in ("index_close", "index_chg"):
            if c.day not in idx_cache:
                idx_cache[c.day] = f["index"](c.day)
            off = idx_cache[c.day]
            if off is None:
                out.append(Finding("⚪", c, note="官方指數不可得"))
                continue
            val = off[0] if c.kind == "index_close" else off[1]
            out.append(_judge(c, val))
        elif c.kind in ("inst_total", "inst_foreign"):
            if c.day not in flow_cache:
                flow_cache[c.day] = f["flows"](c.day)
            off = flow_cache[c.day]
            key = "total" if c.kind == "inst_total" else "foreign"
            if not off or key not in off:
                out.append(Finding("⚪", c, note="官方法人金額不可得"))
                continue
            out.append(_judge(c, off[key]))
        elif c.kind == "tx_net":
            if c.day not in tx_cache:
                tx_cache[c.day] = f["tx"](c.day)
            off2 = tx_cache[c.day]
            if off2 is None:
                out.append(Finding("⚪", c, note="期交所淨額不可得"))
                continue
            out.append(_judge(c, off2))
        elif c.kind.startswith("us_"):
            key = c.kind.split("_")[1]
            if key not in us_cache:
                us_cache[key] = f["us"](key)
            ser = us_cache[key]
            row = (ser or {}).get(c.day.isoformat())
            if not row:
                out.append(Finding("⚪", c, note=f"官方 {key} 序列不可得或無該日"))
                continue
            close, chg = row
            if c.kind.endswith("_close"):
                out.append(Finding("🟢" if _tol_ok(c.kind, _best(c, close), close) else "🔴",
                                   c, close))
            else:
                if chg is None:
                    out.append(Finding("⚪", c, note="無前日收盤可算漲跌%"))
                    continue
                a, b = c.value, abs(chg)
                if c.qual == "逾":                     # 「逾 5%」＝下限語意：官方 ≥ 標稱即合理
                    ok = (b >= a - 0.05) and (b <= a + 2.0)
                elif c.qual in ("近", "約"):
                    ok = abs(a - b) <= 0.6
                else:
                    ok = _tol_ok(c.kind, a, b)
                out.append(_judge(c, chg, ok))
    return out
