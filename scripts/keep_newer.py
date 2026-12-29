"""重推前挑新的：兩班同時跑，先開始的那一班後推，`git pull --rebase -X theirs` 會拿它手上比較舊的資料蓋掉 main 剛更新的
（2026-12-23 15:49 新飆股的紀錄從 12/23 退回 12/22，19:07 那班才補回來）。這支在 pull 之後、重建網頁之前跑：
本班改過的 data/ 檔案，main 那一份的最後日期比較晚就換回 main 的。只換檔案、不 commit（後面那幾行 git add 會帶進去）。

一天一個檔的分片（data/lab/mkt、pos…）兩邊日期一定一樣，改看內容：main 有、本班沒有的那幾塊（例如櫃買行情 q_tp）併進本班的檔
（同一天 15:49 那次，977 檔櫃買行情也是這樣不見的，19:07 才補回來）。

最後重算持股簡介缺口檔（recount_gap）。

用法：python3 scripts/keep_newer.py [main 的位置，預設 origin/main]
"""
from __future__ import annotations

import gzip
import json
import re
import subprocess
import sys
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
SKIP = {"made", "gen", "updated", "asof", "as_of", "ts", "next", "ed", "fetched", "fetched_at", "seen"}       # 產生、抓取的時間與將來的日期：不代表資料到哪天
DATE = re.compile(r"(20\d\d)[-/]([01]\d)[-/]([0-3]\d)")
DAY_FILE = re.compile(r"/20\d\d-[01]\d-[0-3]\d\.json\.gz$")
MAX_BYTES = 12_000_000


def _git(*a: str) -> bytes:
    return subprocess.run(["git", *a], cwd=ROOT, capture_output=True, check=False).stdout


def _load(raw: bytes, path: str):
    try:
        return json.loads(gzip.decompress(raw) if path.endswith(".gz") else raw)
    except (OSError, ValueError, EOFError, zlib.error):
        return None


def _day(s: str) -> str:
    m = DATE.match(s)
    return "-".join(m.groups()) if m else ""


def last_day(raw: bytes, path: str, today: str) -> str | None:
    """檔案內容（.json／.json.gz）裡最後的資料日期（今天以後的不算）；讀不懂＝None。"""
    doc = _load(raw, path)
    if doc is None:
        return None
    best = ""
    todo = [doc]
    while todo:
        x = todo.pop()
        if isinstance(x, dict):
            for k, v in x.items():
                if k in SKIP:
                    continue
                if best < _day(k) <= today:
                    best = _day(k)
                todo.append(v)
        elif isinstance(x, list):
            todo.extend(x)
        elif isinstance(x, str):
            if best < _day(x) <= today:
                best = _day(x)
    return best or None


def add_missing(ref: str = "origin/main") -> list[tuple[str, list[str]]]:
    """一天一個檔的分片：main 有、本班沒有（或是空的）的頂層那幾塊併進本班的檔 → [(檔, 併進來的鍵)]。"""
    from arm import fileio
    from arm.lab import store
    out = []
    for f in _git("diff", "--name-only", "--diff-filter=M", ref, "--", "data/lab").decode().split("\n"):
        if not DAY_FILE.search(f) or not (ROOT / f).is_file():
            continue
        mine, main = _load((ROOT / f).read_bytes(), f), _load(_git("show", f"{ref}:{f}"), f)
        if not isinstance(mine, dict) or not isinstance(main, dict):
            continue
        ks = sorted(k for k, v in main.items() if v and not mine.get(k))
        if ks:
            fileio.write_bytes(ROOT / f, store._dump({**mine, **{k: main[k] for k in ks}}))
            out.append((f, ks))
    return out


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


def recount_gap() -> None:
    """持股簡介缺口檔是算出來的，兩班各寫一份會被逐行拼成「數量用這班的、清單用那班的」
    （2026-12-29 21:59：清單有 TIMKEN、數量寫 0，補簡介那一步看到 0 就跳過）→ 用合併後的持股重算一次。"""
    try:
        subprocess.run([sys.executable, "scripts/check_holdings_intro.py"], cwd=ROOT, check=False, timeout=60)
        subprocess.run(["git", "add", "-f", "data/holdings_intro_gap.json"], cwd=ROOT, check=False)
    except subprocess.TimeoutExpired:
        print("[挑新的] 持股簡介缺口重算逾時，沿用合併後的檔")


def main() -> None:
    ref = sys.argv[1] if len(sys.argv) > 1 else "origin/main"
    for f, a, b in pick(ref):
        subprocess.run(["git", "checkout", ref, "--", f], cwd=ROOT, check=False)
        print(f"[挑新的] {f}：本班到 {a}、main 到 {b} → 用 main 的")
    for f, ks in add_missing(ref):
        print(f"[挑新的] {f}：本班少了 {'、'.join(ks)} → 從 main 併進來")
    recount_gap()


if __name__ == "__main__":
    main()
