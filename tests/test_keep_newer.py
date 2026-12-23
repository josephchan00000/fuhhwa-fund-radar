"""重推前挑新的（scripts/keep_newer.py）：先開始、後推的那一班，不把 main 上比較新的資料蓋回舊的。"""
import gzip
import json
import re
import subprocess
from pathlib import Path

import scripts.keep_newer as K

ROOT = Path(__file__).resolve().parents[1]


def test_last_day_reads_keys_and_values_but_not_made():
    b = lambda d: json.dumps(d).encode()                                       # noqa: E731
    assert K.last_day(b({"made": "2026-12-24", "nav": {"2026-12-22": 1}, "hold": [{"ent": "2026-12-21"}]}), "a.json", "2026-12-24") == "2026-12-22"
    assert K.last_day(gzip.compress(b({"s": {"2026-12-23": 1, "2027-01-05": 2}})), "a.json.gz", "2026-12-24") == "2026-12-23"      # 將來的日期不算
    assert K.last_day(b"not json", "a.json", "2026-12-24") is None and K.last_day(b({"x": 1}), "a.json", "2026-12-24") is None


def test_pick_and_restore_in_a_real_repo(tmp_path, monkeypatch):
    git = lambda *a: subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *a], cwd=tmp_path, check=True, capture_output=True)  # noqa: E731
    (tmp_path / "data").mkdir()
    f, g = tmp_path / "data/live.json", tmp_path / "data/other.json"
    git("init", "-q", "-b", "main")
    f.write_text('{"d": "2026-12-23"}')
    g.write_text('{"d": "2026-12-22"}')
    git("add", "."), git("commit", "-q", "-m", "main 比較新")
    f.write_text('{"d": "2026-12-22"}')                                       # 本班手上比較舊
    g.write_text('{"d": "2026-12-23"}')                                       # 本班比較新：留本班的
    git("add", "."), git("commit", "-q", "-m", "本班")
    monkeypatch.setattr(K, "ROOT", tmp_path)
    assert K.pick("HEAD~1", "2026-12-24") == [("data/live.json", "2026-12-22", "2026-12-23")]
    monkeypatch.setattr(K.sys, "argv", ["x", "HEAD~1"])
    K.main()
    assert "12-23" in f.read_text() and "12-23" in g.read_text()


def test_every_retry_loop_uses_it():
    for w in ("daily.yml", "afterhours_refresh.yml", "etf_holdings.yml"):
        s = (ROOT / ".github/workflows" / w).read_text(encoding="utf-8")
        a = [m.end() for m in re.finditer(r"git pull --rebase --autostash -X theirs origin main[^\n]*\n", s)]
        assert a and all(s[i:i + 200].lstrip().startswith("timeout 120 python3 scripts/keep_newer.py") for i in a), w
