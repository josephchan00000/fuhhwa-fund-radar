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
    z = bytearray(gzip.compress(b({"d": "2026-12-23"})))
    z[12] ^= 0xFF                                                             # 壞掉的壓縮檔：當成讀不懂，不能整支停掉
    assert K.last_day(bytes(z), "a.json.gz", "2026-12-24") is None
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


def test_slash_dates_and_fetch_times():
    b = lambda d: json.dumps(d).encode()                                       # noqa: E731
    assert K.last_day(b({"nav_date": "2026/12/23", "src": {"x": {"fetched": "2026-12-24 01:00"}}}), "a.json", "2026-12-24") == "2026-12-23"


def test_same_day_shard_keeps_the_block_only_main_has(tmp_path, monkeypatch):
    """2026-12-23 15:49：本班的分片沒有櫃買行情（q_tp），推上去就把 main 剛抓好的蓋掉了。"""
    git = lambda *a: subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *a], cwd=tmp_path, check=True, capture_output=True)  # noqa: E731
    f = tmp_path / "data/lab/mkt/2026-12-23.json.gz"
    f.parent.mkdir(parents=True)
    z = lambda d: gzip.compress(json.dumps(d).encode())                        # noqa: E731
    git("init", "-q", "-b", "main")
    f.write_bytes(z({"date": "2026-12-23", "q_tw": {"2330": 1}, "q_tp": {"6488": 2}, "i_tw": {}}))
    git("add", "."), git("commit", "-q", "-m", "main")
    f.write_bytes(z({"date": "2026-12-23", "q_tw": {"2330": 9}, "m_tw": {"2330": 3}}))
    git("add", "."), git("commit", "-q", "-m", "本班")
    monkeypatch.setattr(K, "ROOT", tmp_path)
    monkeypatch.setattr(K.sys, "argv", ["x", "HEAD~1"])
    K.main()
    assert json.loads(gzip.decompress(f.read_bytes())) == {"date": "2026-12-23", "q_tw": {"2330": 9}, "m_tw": {"2330": 3}, "q_tp": {"6488": 2}}
    assert K.add_missing("HEAD~1") == []


def test_every_retry_loop_uses_it():
    for w in ("daily.yml", "afterhours_refresh.yml", "etf_holdings.yml"):
        s = (ROOT / ".github/workflows" / w).read_text(encoding="utf-8")
        a = [m.end() for m in re.finditer(r"git pull --rebase --autostash -X theirs origin main[^\n]*\n", s)]
        assert a and all(s[i:i + 200].lstrip().startswith("timeout 120 python3 scripts/keep_newer.py") for i in a), w


def test_intro_gap_is_recounted_after_the_merge(monkeypatch):
    """2026-12-29 21:59：兩班各寫一份缺口檔，被逐行拼成「count 0、items 有 TIMKEN」→ 換完檔案以後要重算、放進同一筆 commit。"""
    done = []
    monkeypatch.setattr(K, "pick", lambda ref: done.append("pick") or [])
    monkeypatch.setattr(K, "add_missing", lambda ref: done.append("add") or [])
    monkeypatch.setattr(K.subprocess, "run", lambda a, **k: done.append(" ".join(a[1:])))
    monkeypatch.setattr(K.sys, "argv", ["keep_newer.py"])
    K.main()
    assert done == ["pick", "add", "scripts/check_holdings_intro.py", "add -f data/holdings_intro_gap.json"]

    def slow(a, **k):
        raise subprocess.TimeoutExpired(a, 60)
    monkeypatch.setattr(K.subprocess, "run", slow)
    K.recount_gap()                                                            # 逾時不擋推送
