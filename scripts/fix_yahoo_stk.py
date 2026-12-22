#!/usr/bin/env python3
"""Yahoo 漏掉的配股：真的配股，Yahoo 卻當成現金增資、只換算除權前幾天 → 那幾天以前的價格沒換，除權那幾天看起來多跌了一截。
把 v3px、yh、yhl 裡這幾檔、換算開始那天以前的開高低收（還原收盤）× 倍數、成交量 ÷ 倍數。清單＝data/lab/unit_old.json 的 miss
（scripts/run_unit_old.py：證交所除權息表＋月底發行股數剛好多了那個倍數，月底官方收盤 ÷ Yahoo 收盤卻沒有跳）。改過的寫在檔裡的 fx，重跑不會改兩次。

  TZ=Asia/Taipei python3 scripts/fix_yahoo_stk.py
"""
from __future__ import annotations

import bisect
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from arm.lab import store, trades                                        # noqa: E402


def start(R: trades.Raw, c: str, ex: str, k: float) -> str:
    """除權日前 12 個交易日裡，Yahoo 從哪一天開始用換算過的價（之前的沒換）：當時價一定落在升降單位上，前一天看官方的除權前收，再往前挑開高低收離升降單位的誤差合計最小的切法。"""
    doc = R.doc(c)
    i = bisect.bisect_left(doc["t"], ex)
    later = next((q for d, q in zip(*R._meas(c)[:2]) if d >= ex), 1.0)     # 除權以後的量測點：之後還有配股的，兩邊都要再乘
    days = [j for j in range(max(i - 12, 0), i) if doc["c"][j]]

    def off(j: int, f: float) -> float:                                    # 離升降單位多遠（0～0.5 格）
        return sum(abs((r := doc[x][j] * f / trades.tick(doc[x][j] * f)) - round(r)) for x in ("o", "h", "l", "c") if doc[x][j])
    cost = lambda n: sum(off(j, later) for j in days[:n]) + sum(off(j, later / k) for j in days[n:])   # noqa: E731
    before = next((x[1] for x in R.ev.get(c) or [] if x[0] == ex), None)   # 除權前收（官方）：前一天的價有沒有換過，直接看得出來
    last = doc["c"][days[-1]] * later if days else None
    done = bool(before and last and abs(last / k / before - 1) < abs(last / before - 1))
    cut = min(range(len(days)) if done else [len(days)], key=lambda n: (round(cost(n), 3), -n))
    return doc["t"][days[cut]] if cut < len(days) else ex


def main() -> int:
    R = trades.Raw()
    for ex, c, k in (store.read_json("unit_old.json", {}) or {}).get("miss") or []:
        d0 = start(R, c, ex, k)
        done = []
        for kind in ("v3px", "yh", "yhl"):
            doc = store.read(kind, c)
            if not doc or any(x[0] == ex for x in doc.get("fx") or []):
                continue
            r = lambda x: None if x is None else round(x * k, 4)          # noqa: E731
            if kind == "v3px":
                n = bisect.bisect_left(doc["t"], d0)
                for f in ("o", "h", "l", "c", "a"):
                    if doc.get(f):
                        doc[f][:n] = [r(x) for x in doc[f][:n]]
                doc["v"][:n] = [None if x is None else round(x / k) for x in doc["v"][:n]]
            else:
                for d, q in doc["q"].items():
                    if d < d0:
                        doc["q"][d] = [r(x) for x in q[:4]] + [None if q[4] is None else round(q[4] / k)] + list(q[5:])
            doc["fx"] = sorted((doc.get("fx") or []) + [[ex, k]])
            store.write(kind, c, doc)
            done.append(kind)
        print(ex, c, k, "從", d0, "開始才換算；改了", done or "（改過了）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
