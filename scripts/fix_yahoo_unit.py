#!/usr/bin/env python3
"""Yahoo 日線的股數單位整批改對（arm/lab/yunit.py；平常抓完就會自動跑，這支是人工重跑或試算用）。

  TZ=Asia/Taipei python3 scripts/fix_yahoo_unit.py [--dry]
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from arm.lab import yunit                                                # noqa: E402

if __name__ == "__main__":
    done = yunit.run(dry="--dry" in sys.argv)
    for kind, c, runs in done:
        print(kind, c, "、".join(runs))
    print(f"[Yahoo 單位] 改了 {len(done)} 個檔（{len({c for _, c, _ in done})} 家）")
