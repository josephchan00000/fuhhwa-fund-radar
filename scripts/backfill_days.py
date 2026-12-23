#!/usr/bin/env python3
"""2013 年起每一個交易日的官方全市場行情（證交所 MI_INDEX、櫃買 dailyQuotes，一天一次請求）→ data/lab/twpx/{代號}.json.gz（當時價，沒有任何換算）。

以前的長歷史是 Yahoo 的，股數單位常換錯，用官方月底收盤去猜哪幾天錯、修了又修（wiki/lab/chip-data.md「Yahoo 換算股數會錯」）；
官方每天都有公布，抓回來就不用猜（wiki/lessons.md「官方有公布的數字就去抓，不要用估的」）。
每天一檔先放在 --cache（CI 的快取，沒抓完下一輪接著抓），最後轉成一檔股票一份：
  {"m": tw|tp|tw+tp, "src": "twse", "t": [日期], "o","h","l","c","v": [...], "val": [成交金額]}
**容器不跑**（被擋）；lab_backfill.yml 模式 pxfill。交易日看證交所日曆（trades.twdays），2026-06-03 起已有每日分片 data/lab/mkt。
用法：TZ=Asia/Taipei python3 scripts/backfill_days.py --cache DIR [--budget-min 320] [--only 2013-01-02,2020-03-19]
"""
from __future__ import annotations

import argparse
import gzip
import json
import sys
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from arm import fileio, http                                                    # noqa: E402
from arm.lab import market, store, trades                                 # noqa: E402
from arm.lab.v3data import stock                                          # noqa: E402

FROM, TO = "2013-01-01", "2026-06-03"                                     # 之後每天的分片 data/lab/mkt 都有
KEYS = ("o", "h", "l", "c", "v", "val")


def path(root: Path, mkt: str, d: str) -> Path:
    return root / mkt / f"{d}.json.gz"


def gz(url: str, *, retries: int = 2, timeout: int = 25, use_cache: bool = False) -> bytes:
    """同 arm.http.get_bytes，多要一份壓縮過的（櫃買一天約 1MB，不壓縮要十幾秒）。"""
    b = http.get_bytes(url, retries=retries, timeout=timeout, use_cache=False, headers={"Accept-Encoding": "gzip"})
    return gzip.decompress(b) if b[:2] == b"\x1f\x8b" else b


def pick_tpex(d: str) -> None:
    """櫃買兩種日期寫法各問一次：量時間、看回應的是不是那一天，對的那個排前面（不然每天都先白問一次）。"""
    ok, T = [], market.TPEX["quotes"]
    for i, tmpl in enumerate(T):
        t = time.time()
        doc, st = market._get(tmpl.format(roc=market.roc(d), ad=market.ad(d)), sleep=1)
        bad = market.tpex_date_mismatch(doc, d) if st == "ok" else st
        n = len(market.parse_tp_quotes(doc)) if st == "ok" else 0
        print(f"[行情 tp] 寫法 {i}：{time.time() - t - 1:.1f} 秒、{n} 檔、{bad or '日期對'}", flush=True)
        ok.append((bool(bad) or not n, i))
    market.TPEX["quotes"] = tuple(T[i] for _, i in sorted(ok))


def line(root: Path, mkt: str, days: list[str], end: float) -> None:
    """一個市場一條線：缺哪天抓哪天；連續失敗就歇久一點，抓不到的這一輪最後再試一次。"""
    todo, bad = [d for d in days if not path(root, mkt, d).exists()], 0
    print(f"[行情 {mkt}] 要抓 {len(todo)} 天", flush=True)
    for turn in range(2):
        left = []
        for n, d in enumerate(todo):
            if time.time() > end:
                print(f"[行情 {mkt}] 時間到，停在 {d}（還缺 {len(todo) - n + len(left)} 天）", flush=True)
                return
            data, st, _ = market.fetch_part(f"q_{mkt}", d)
            if data:
                bad = 0
                fileio.write_bytes(path(root, mkt, d), gzip.compress(json.dumps({c: q[:6] for c, q in data.items() if stock(c)}, separators=(",", ":")).encode()))
            else:
                bad += 1
                left.append(d)
                print(f"  ✗ {mkt} {d} {st}", flush=True)
                time.sleep(min(20 * bad, 180))
            if n % 250 == 0:
                print(f"[行情 {mkt}] {d}（{n}／{len(todo)}）", flush=True)
        todo = left
        if not todo:
            break
    print(f"[行情 {mkt}] 完，還缺 {len(todo)} 天 {todo[:20]}", flush=True)


def build(root: Path) -> None:
    """每天一檔 → 每檔股票一份。同一天兩個市場都有（上櫃轉上市）不會發生；沒成交（收盤空白）的那天沒有列。"""
    by: dict[str, dict] = {}
    for mkt in ("tw", "tp"):
        for p in sorted((root / mkt).glob("*.json.gz")):
            d = p.name[:10]
            for c, q in json.loads(gzip.decompress(p.read_bytes())).items():
                by.setdefault(c, {})[d] = (mkt, q)
    for c, v in by.items():
        t = sorted(v)
        store.write("twpx", c, {"m": "+".join(sorted({v[d][0] for d in t}, reverse=True)), "src": "twse", "t": t, **{k: [v[d][1][i] for d in t] for i, k in enumerate(KEYS)}})
    print(f"[行情] 寫了 {len(by)} 檔", flush=True)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--cache", type=Path, required=True)
    ap.add_argument("--budget-min", type=float, default=320)
    ap.add_argument("--only", default="")
    o = ap.parse_args()
    end = time.time() + o.budget_min * 60
    days = o.only.split(",") if o.only else [d for d in trades.twdays() if FROM <= d < TO]
    market.get_bytes = gz
    pick_tpex(days[-1])
    ts = [threading.Thread(target=line, args=(o.cache, m, ds, end)) for m, ds in [("tw", days)] + [("tp", days[i::4]) for i in range(4)]]
    for t in ts:
        t.start()
    for t in ts:
        t.join()
    build(o.cache)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
