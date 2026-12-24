#!/usr/bin/env python3
"""一次性：個股卡要的證監會項目（secfin.CARD_TAGS）先抓一份來試（docs/lab_uscard80_plan.md 第 8 節）；平常由每週六的 companyfacts.zip 帶。
data/lab/_cardsec_codes.json（要抓的代號）→ data/lab/_cardsec.json.gz：{代號: {"cik", "x": {...}}}。聯絡 email 只從 SEC_CONTACT_EMAIL 讀，不印、不存。"""
from __future__ import annotations

import gzip
import json
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from arm.lab import secfin as SF  # noqa: E402

D = ROOT / "data" / "lab"


def main() -> None:
    email = SF.contact()
    if not email:
        print("[cardsec] 沒有 SEC_CONTACT_EMAIL，跳過")
        return
    codes = json.loads((D / "_cardsec_codes.json").read_text(encoding="utf-8"))
    tick = SF.fetch_tickers(email)

    def one(c):
        cik = tick.get(c)
        if cik is None:
            return c, None, "沒有 CIK"
        for k in range(3):
            try:
                time.sleep(0.35)
                doc = SF.fetch_facts(cik, email)
                return c, {"cik": cik, "f": SF.extract(doc, start="2018-07-01"), "x": SF.extract(doc, start=SF.CARD_START, tags=SF.CARD_TAGS)}, "ok"
            except Exception as e:                            # noqa: BLE001
                msg = f"{type(e).__name__}: {str(e)[:80]}"
                time.sleep(2 * (k + 1))
        return c, None, msg

    t0, out = time.time(), {}
    with ThreadPoolExecutor(max_workers=3) as ex:            # 每秒不到 9 個請求
        for c, x, msg in ex.map(one, codes):
            if x:
                out[c] = x
            else:
                print(f"[cardsec] {c}：{msg}")
    with gzip.open(D / "_cardsec.json.gz", "wt", encoding="utf-8") as f:
        json.dump(out, f, separators=(",", ":"))
    print(f"[cardsec] {len(out)}／{len(codes)} 家（{time.time() - t0:.0f}s）")


if __name__ == "__main__":
    main()
