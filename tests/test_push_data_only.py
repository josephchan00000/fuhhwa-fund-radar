"""三次都被搶先時只推資料（scripts/push_data_only.sh）：抓好的資料不能丟，網頁用 main 現有的那一版。"""
import json
import os
import shutil
import subprocess
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
FLOWS = ("daily", "afterhours_refresh", "etf_holdings")


def _repo(tmp_path):
    env = {**os.environ, "GIT_CONFIG_GLOBAL": "/dev/null", "GIT_CONFIG_SYSTEM": "/dev/null", "GITHUB_REPOSITORY": "o/r",
           "PATH": f"{tmp_path / 'bin'}:{os.environ['PATH']}"}
    (tmp_path / "bin").mkdir()
    gh = tmp_path / "bin/gh"                                      # 假的 gh：記下派了什麼
    gh.write_text(f'#!/bin/sh\necho "$@" >> {tmp_path}/gh.txt\n')
    gh.chmod(0o755)

    def sh(cwd, *a, check=True):
        return subprocess.run(a, cwd=cwd, env=env, check=check, capture_output=True, text=True)

    def clone(name):
        sh(tmp_path, "git", "clone", "-q", "origin.git", name)
        for k, v in (("user.name", "t"), ("user.email", "t@t"), ("push.default", "simple")):
            sh(tmp_path / name, "git", "config", k, v)
        return tmp_path / name
    sh(tmp_path, "git", "init", "-q", "--bare", "-b", "main", "origin.git")
    a = clone("a")
    for d in ("data", "dashboard", "scripts", "reports/macrocal", "arm"):
        (a / d).mkdir(parents=True)
    shutil.copy(ROOT / "scripts/keep_newer.py", a / "scripts")
    shutil.copy(ROOT / "arm/clock.py", a / "arm")
    (a / "arm/__init__.py").write_text("")
    for f, t in (("data/etf.json", '{"d": "2026-12-22"}'), ("data/chips.json", '{"d": "2026-12-22"}'), ("dashboard/index.html", "舊頁\n"),
                 ("dashboard/old.json", "{}"), ("reports/macrocal/x.md", "舊\n")):
        (a / f).write_text(t)
    sh(a, "git", "add", "."), sh(a, "git", "commit", "-qm", "起點"), sh(a, "git", "push", "-q", "origin", "HEAD:main")
    sh(a, "git", "branch", "-u", "origin/main")
    return sh, a, clone("b")


def _put(d, files, sh, msg):
    for f, t in files.items():
        (d / f).write_text(t)
    sh(d, "git", "add", "-A", *files), sh(d, "git", "commit", "-qm", msg)


def test_data_lands_even_when_someone_else_pushed_first(tmp_path):
    sh, a, b = _repo(tmp_path)
    _put(b, {"data/chips.json": '{"d": "2026-12-23"}', "dashboard/index.html": "別班的新頁\n", "reports/macrocal/x.md": "別班補的\n"}, sh, "別班")
    sh(b, "git", "push", "-q")
    (a / "dashboard/old.json").unlink()                          # 本班的建頁刪掉一個舊檔
    _put(a, {"data/etf.json": '{"d": "2026-12-23"}', "data/new.json": '{"d": "2026-12-23"}', "data/chips.json": '{"d": "2026-12-21"}',
             "dashboard/index.html": "本班的頁\n", "dashboard/x.html": "本班的頁\n", "reports/macrocal/x.md": "本班的舊底稿\n"}, sh, "本班")
    sh(a, "git", "add", "-A", "dashboard"), sh(a, "git", "commit", "-q", "--amend", "--no-edit")
    r = sh(a, "bash", str(ROOT / "scripts/push_data_only.sh"), "reports/macrocal", check=False)
    assert r.returncode == 0, r.stdout + r.stderr
    show = lambda f: sh(b, "git", "show", f"origin/main:{f}").stdout           # noqa: E731
    sh(b, "git", "fetch", "-q")
    assert json.loads(show("data/etf.json"))["d"] == "2026-12-23" and json.loads(show("data/new.json"))["d"] == "2026-12-23"      # 本班抓到的進去了
    assert json.loads(show("data/chips.json"))["d"] == "2026-12-23"                                                              # 別班比較新的沒被蓋掉
    assert show("dashboard/index.html") == "別班的新頁\n" and show("reports/macrocal/x.md") == "別班補的\n"                       # 網頁、行事曆用 main 那一份
    names = sh(b, "git", "diff", "--name-only", "origin/main~1", "origin/main").stdout.split()
    assert sorted(names) == ["data/etf.json", "data/new.json"]
    assert "daily.yml/dispatches" in (tmp_path / "gh.txt").read_text() and "inputs[pages]=true" in (tmp_path / "gh.txt").read_text()


def test_nothing_left_to_push_and_plain_push(tmp_path):
    sh, a, b = _repo(tmp_path)
    _put(b, {"data/etf.json": '{"d": "2026-12-23"}'}, sh, "別班"), sh(b, "git", "push", "-q")
    _put(a, {"data/etf.json": '{"d": "2026-12-23"}', "dashboard/index.html": "本班的頁\n"}, sh, "本班")
    r = sh(a, "bash", str(ROOT / "scripts/push_data_only.sh"), check=False)
    assert r.returncode == 0 and "已經有一樣的資料" in r.stdout and not (tmp_path / "gh.txt").exists()
    _put(a, {"dashboard/index.html": "剛重建好的頁\n"}, sh, "本班")                  # 沒人搶先：重建好的那一版直接推，不用另外派
    r = sh(a, "bash", str(ROOT / "scripts/push_data_only.sh"), check=False)
    sh(b, "git", "fetch", "-q")
    assert r.returncode == 0 and sh(b, "git", "show", "origin/main:dashboard/index.html").stdout == "剛重建好的頁\n" and not (tmp_path / "gh.txt").exists()


def test_fails_when_push_never_works(tmp_path):
    sh, a, _ = _repo(tmp_path)
    _put(a, {"data/etf.json": '{"d": "2026-12-23"}'}, sh, "本班")
    hook = tmp_path / "origin.git/hooks/pre-receive"
    hook.write_text("#!/bin/sh\nexit 1\n"), hook.chmod(0o755)
    (tmp_path / "bin/sleep").write_text("#!/bin/sh\n"), (tmp_path / "bin/sleep").chmod(0o755)
    assert sh(a, "bash", str(ROOT / "scripts/push_data_only.sh"), check=False).returncode == 1


def test_all_three_flows_use_it():
    for w in FLOWS:
        d = yaml.safe_load((ROOT / f".github/workflows/{w}.yml").read_text(encoding="utf-8"))
        st = [s for j in d["jobs"].values() for s in j["steps"] if "push_data_only.sh" in str(s.get("run"))]
        assert len(st) == 1 and "GH_TOKEN" in st[0]["env"] and d["permissions"]["actions"] == "write", w
        run = st[0]["run"]
        assert run.index("done\n") < run.index("push_data_only.sh") < run.index("push 連續失敗"), w
