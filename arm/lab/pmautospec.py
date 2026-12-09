"""盤前作戰圖每天自動挑最準的版本（pmautospec VER 1；docs/lab_premarket_plan.md 第 18 節）。
2026-12-09 寫定、算任何成績之前 commit。

使用者 2026-12-09：「選擇權每日優化就直接覆蓋既有策略沒關係 重點是你要可以越來越精準 把每次的錯誤都可以累積成經驗
如果發現更差可以再換回去」。四個決定：點位和範圍分開挑、看最近 20 個交易日、分數差 5% 以上才換上或換回、
每天在事前列好的參數組合裡挑＋每週由 Claude 看錯誤紀錄提新算法（加候選＝VER＋1、寫清楚看了哪些錯誤）。

只用在選擇權頁的盤前作戰圖（09:01 估計點位、八成範圍）；不拿錢。

兩個時點（各自挑、規則相同）
  A 清晨（05:08 公布）：基準漲跌 Δ＝k 的夜盤最後價 − k 前一天日盤收盤（同 pmestspec 的 E1）。
  B 重估（08:46 公布）：基準漲跌 Δ＝k 當天日盤開盤價 − k 前一天日盤收盤（同 pmestspec 的 E2）。
  k、C（前一天加權指數收盤）、目標 O（09:01:00 的 5 秒指數）、正常波動 em、日子都同 pmestspec VER 1。
  誤差 e＝O − 公布的點位。

點位候選（每個時點 BETAS × BIAS 個）
  估＝C ＋ β × Δ ＋（有修偏差時）前 BIAS_N 天「同一個 β 不修偏差版」的 e 的中位數。
  β＝1、不修偏差＝現行（pmestspec 的 E1／E2）。

範圍候選（八成範圍＝公布的點位 ± h）
  R0（現行）：h＝前面所有日子（至少 MIN_HIST 天）「β＝1、不修偏差版」|e|/em 的 P80 百分位 × 今天的 em。
  K{k}：h＝k × em，k 在 KS 裡。
  Q20、Q60：h＝前 20／60 天「公布的點位」|e|/em 的 P80 百分位 × em。
  R1：R0 的 h × clamp（前 N 天（當天高低差 ÷ em）中位數 ÷ RANGE_NORM，R1_CLAMP）（同 pmrevspec 的影子版本）；
      當天高低差＝09:00:05 起的最高 − 最低（同 pmreview）。

分數（只用公布那一刻以前已經知道結果的日子：最近 N 個）
  點位：|e| 的中位數（點），越小越好；每個候選都用它自己的估去算 e。
  範圍：區間分數 IS÷em 的平均，越小越好：IS＝2h ＋（2/α）× max(0, |e| − h)，α＝ALPHA（八成範圍＝0.2）；
        e 用「那一天公布的點位」的誤差（範圍是圍著公布的點位畫的）。
        這個分數在 h 剛好是 |e| 的八成位置時最小：包住太少扣分、寬到沒參考性也扣分。

每天怎麼挑（每個時點、點位與範圍各自）
  1. 先挑點位，再用挑好的點位算範圍候選的分數、挑範圍。
  2. 現在用的版本 L、分數最低的版本 B；B 的分數 ≤ L 的分數 ×（1 − HYST）才換成 B，否則照用 L（同分不換）。
     換回舊版也是同一條（舊版分數比現行低 5% 以上就換回去）。
  3. 候選要在這 N 天都有分數才能參加；開始時 L＝現行（β＝1 不修偏差、R0）。

歷史試算與判定（每個時點、點位與範圍分開判）
  評估日＝每個候選都有 N 天分數、R0 有 MIN_HIST 天之後的日子；依日期切前後兩半。
  點位：自動挑的 |e| 中位數比現行（β＝1 不修偏差）小，而且前後兩半都小 → 過。
  範圍：自動挑的 IS÷em 平均比現行 R0 小，而且前後兩半都小 → 過。
  過的那一部分上線（盤前作戰圖、08:46 重估、推播都用自動挑的）；沒過的那一部分照舊用現行版，照實寫、附下一步。
只列（不判定）：八成範圍實際包住的比例（目標 80%）、每年換版次數、每個候選被用的天數比例、
  最近 20 天自動挑 vs 現行、事後看全期最好的固定版本（用到未來，只當參考）。

上線後
  每天記一筆（只增不改）：時點、公布的點位與範圍、用哪一版、各候選分數前三名、實際、誤差、有沒有換版與為什麼。
  每週 Claude 看錯誤紀錄（主因是夜盤收盤後到 08:45，還是 08:45 到 09:01）提新候選：寫進這份規格（VER＋1）、
  寫明看了哪幾天的哪種錯誤；新候選的過去分數用同樣的資料重算，和其他候選同一條規則競爭。
要改＝VER＋1，不在看過結果之後改這一版。
"""
from __future__ import annotations

import hashlib
import json

VER = 1
SPEC_DATE = "2026-12-09"

STAGES = ("A", "B")                 # A＝清晨（夜盤）、B＝08:46 重估（日盤開盤）
N = 20                              # 比較最近幾個交易日
HYST = 0.05                         # 分數要低 5% 以上才換上／換回
BETAS = (0.7, 0.8, 0.9, 1.0, 1.1)   # 基準漲跌照算幾成
BIAS = (False, True)                # 修不修最近的偏差
BIAS_N = 20                         # 偏差看前幾天
ALPHA = 0.2                         # 八成範圍
P80 = 80
MIN_HIST = 250                      # R0 至少要幾天歷史
KS = (0.30, 0.35, 0.40, 0.45, 0.50, 0.55, 0.60, 0.70)
QN = (20, 60)                       # Q20、Q60
RANGE_NORM = 1.6                    # 同 pmrevspec
R1_CLAMP = (1.0, 2.0)               # 同 pmrevspec
LIVE_PT = "b1.0"                    # 現行點位
LIVE_RG = "R0"                      # 現行範圍


def pt_ids() -> list[str]:
    return [f"b{b:.1f}" + ("+" if bias else "") for b in BETAS for bias in BIAS]


def rg_ids() -> list[str]:
    return ["R0"] + [f"K{k:.2f}" for k in KS] + [f"Q{n}" for n in QN] + ["R1"]


def name(cid: str) -> str:
    """給頁面與推播的白話名字。"""
    if cid.startswith("b"):
        b = float(cid[1:].rstrip("+"))
        s = "漲跌照算" if b == 1.0 else f"漲跌算 {round(b * 10)} 成"
        return s + ("＋修最近偏差" if cid.endswith("+") else "")
    if cid == "R0":
        return "全歷史八成"
    if cid == "R1":
        return "全歷史八成＋最近晃動放大"
    if cid.startswith("K"):
        return f"正常波動 × {float(cid[1:]):.2f}"
    return f"最近 {cid[1:]} 天八成"


def fingerprint() -> str:
    """規格常數的指紋（tests 鎖住；改任何一個都要 VER＋1）。"""
    keys = sorted(k for k, v in globals().items() if k.isupper() and not callable(v))
    blob = json.dumps({k: globals()[k] for k in keys}, sort_keys=True, ensure_ascii=False, default=str)
    return hashlib.sha256(blob.encode()).hexdigest()[:16]
