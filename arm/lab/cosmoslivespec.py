"""宇宙策略「疊在台股計畫上」的紙上成績（使用者 2026-12-23 回「好 這些都是藏在隱藏頁裡的喔」；規劃 docs/lab_cosmos_plan.md 第 7 節）。

規格 LIVE_VER 1（2026-12-23 寫定，起點那天美股還沒收盤）。要改＝LIVE_VER＋1、另開一本，不改舊的。
  拿什麼：cosmospec VER 2 的 STACK——S&P 500、那斯達克 100、美國 10 年期公債、黃金，趨勢引擎同一套參數、合計最多 1 份；不做急跌加碼。
  起點：BASE 那天美股收盤，照當時的部位拿，付一次買進成本。之後每週最後一個交易日收盤後決定、下一個交易日收盤換。
  每天記：那天賺賠占總資金多少（扣交易與換月成本）、收盤後的部位。只增不改；用已經記下的前一天部位算，不回頭重算。
  合在一起：總資金的 RESERVE 留現金當保證金（不算利息）、其他照台股交易計畫、再加上疊加。計畫每天的報酬＝corespec VER 5 回測同一條式子，
    新飆股與財報驚喜用上線後的淨值（ks.live_series）、換不換現金看 core_live、熔斷暫停中的那一份＝利息（財報驚喜代表 ★ 那一半，和回測一樣，它暫停時整半算利息）；都是決定的下一個交易日收盤才換、扣個股成本。
  滿 CHECK 個美股交易日回報一次。**63 天看不出這套會不會賺**，看的是：①算得對不對、做法跑不跑得順；②這段報酬在不在回測 63 天的 5%～95% 裡；
    ③留兩成現金的那一版比只做計畫多還是少。疊加自己從高點跌超過 STOP_X × 回測最慘跌＝先停、回報。
  只放在隱藏頁（盤前・選擇權頁的「策略」分頁）；不進推播、不進選股頁、市場頁、研究紀錄頁與交易計畫。
計算在 arm/lab/cosmoslive.py；這一支不用 numpy——早上 08:46 重估那班（fut_preopen.yml）沒有裝，隱藏頁也要建得出來。
"""
from __future__ import annotations

from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from . import cosmospec as S

LIVE_VER = 1
LIVE_DATE = "2026-12-23"
BASE = "2026-12-23"
CHECK = 63
RESERVE = (0.1, 0.2)
MAIN_RES = 0.2
STOP_X = 1.5

LIVE = Path(__file__).resolve().parents[2] / "data" / "lab" / "cosmos_live.json"
AS = S.STACK["assets"]


def last_done(now: datetime) -> str:
    """最後一個確定過完的美東日期：黃金期貨交易到美東 17:00，當天的收盤價可能是盤中價，所以只收到昨天。"""
    return (now.astimezone(ZoneInfo("America/New_York")).date() - timedelta(days=1)).isoformat()
