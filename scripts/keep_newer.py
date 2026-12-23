"""重推前挑新的：兩班同時跑，先開始的那一班後推，`git pull --rebase -X theirs` 會拿它手上比較舊的資料蓋掉 main 剛更新的
（2026-12-23 15:49 新飆股的紀錄從 12/23 退回 12/22，19:07 那班才補回來）。這支在 pull 之後、重建網頁之前跑：
本班改過的 data/ 檔案，main 那一份的最後日期比較晚就換回 main 的。只換檔案、不 commit（後面那幾行 git add 會帶進去）。

用法：python3 scripts/keep_newer.py [main 的位置，預設 origin/main]
"""
from __future__ import annotations

import gzip
import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
SKIP = {"made", "gen", "updated", "asof", "as_of", "ts", "next", "ed"}       # 產生時間與將來的日期：不代表資料到哪天
DATE = re.compile(r"(20\d\d-[01]\d-[0-3]\d)")
MAX_BYTES = 12_000_000


def _git(*a: str) -> bytes:
    return subprocess.run(["git", *a], cwd=ROOT, capture_output=True, check=False).stdout


def last_day(raw: bytes, path: str, today: str) -> str | None:
    """檔案內容（.json／.json.gz）裡最後的資料日期（今天以後的不算）；讀不懂＝None。"""
    try:
        doc = json.loads(gzip.decompress(raw) if path.endswith(".gz") else raw)
    except (OSError, ValueError, EOFError):
        return None
    best = ""
    todo = [doc]
    while todo:
        x = todo.pop()
        if isinstance(x, dict):
            for k, v in x.items():
                if k in SKIP:
                    continue
                m = DATE.match(k)
                if m and best < m.group(1) <= today:
                    best = m.group(1)
                todo.append(v)
        elif isinstance(x, list):
            todo.extend(x)
        elif isinstance(x, str):
            m = DATE.match(x)
            if m and best < m.group(1) <= today:
                best = m.group(1)
    return best or None


def pick(ref: str = "origin/main", today: str | None = None) -> list[tuple[str, str, str]]:
    """要換回 main 的檔：[(檔, 本班的最後日期, main 的最後日期)]。"""
    from arm.clock import today_tw
    today = today or today_tw().isoformat()
    out = []
    for f in _git("diff", "--name-only", "--diff-filter=M", ref, "--", "data").decode().split("\n"):
        if not f.endswith((".json", ".json.gz")):
            continue
        p = ROOT / f
        if not p.is_file() or p.stat().st_size > MAX_BYTES:
            continue
        mine, main = last_day(p.read_bytes(), f, today), last_day(_git("show", f"{ref}:{f}"), f, today)
        if main and (not mine or mine < main):
            out.append((f, mine or "—", main))
    return out


def main() -> None:
    ref = sys.argv[1] if len(sys.argv) > 1 else "origin/main"
    for f, a, b in pick(ref):
        subprocess.run(["git", "checkout", ref, "--", f], cwd=ROOT, check=False)
        print(f"[挑新的] {f}：本班到 {a}、main 到 {b} → 用 main 的")


if __name__ == "__main__":
    main()
