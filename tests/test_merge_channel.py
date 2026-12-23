"""資料檔自動通道的三方合併（scripts/merge_channel.py；2026-12-23）。"""
import importlib.util
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
_sp = importlib.util.spec_from_file_location("merge_channel", ROOT / "scripts" / "merge_channel.py")
M = importlib.util.module_from_spec(_sp)
_sp.loader.exec_module(M)

UP = lambda items, nt=(), d="2026-12-21": {"as_of": d, "items": [{"name": n, "code": c, "issuer": "甲投信", "raise_hint": h} for n, c, h in items],
                                            "not_tracked": [{"code": c, "name": c, "why": "x"} for c in nt]}


def _one(path, b, o, t):
    f = lambda x: None if x is None else json.dumps(x, ensure_ascii=False, indent=1)
    r = M.one(path, M.FILES[path], f(b), f(o), f(t))
    return None if r is None else json.loads(r)


def test_branch_only_brings_its_own_changes():
    P = "data/etf_upcoming.json"
    base = UP([("A基金", None, "核准"), ("B基金", None, "核准"), ("C基金", None, "核准")], ["001"], "2026-12-20")
    main = UP([("A基金", None, "main 改過"), ("B基金", None, "核准"), ("C基金", None, "核准"), ("D基金", None, "main 新增")], ["001", "002"])
    br = UP([("A基金", None, "核准"), ("B基金", "00500A", "派了代號"), ("E基金", None, "分支新增")], ["001"])
    got = _one(P, base, main, br)
    assert [(i["name"], i["code"], i["raise_hint"]) for i in got["items"]] == [
        ("A基金", None, "main 改過"), ("D基金", None, "main 新增"), ("B基金", "00500A", "派了代號"), ("E基金", None, "分支新增")]
    assert [x["code"] for x in got["not_tracked"]] == ["001", "002"] and got["as_of"] == "2026-12-21"      # 2026-09-23 洗掉的那種
    assert _one(P, base, main, base) is None                         # 舊分支沒動過這個檔 → main 不動
    assert _one(P, main, main, br) == br                             # main 沒變 → 就是分支那份


def test_checks_keep_main_version():
    P = "config/holding_profiles.json"
    pro = lambda **k: {"_note": "n", "profiles": {n: {"intro": v} for n, v in k.items()}}
    assert _one(P, pro(A="1"), pro(A="1", B="2"), pro(A="改", C="3")) == pro(A="改", B="2", C="3")
    for bad in (pro(A=""), {"profiles": {}}):
        try:
            _one(P, pro(A="1", B="2"), pro(A="1", B="2"), bad)
        except (AssertionError, KeyError):
            continue
        raise AssertionError("少了簡介還是併了")
    ix = lambda d, h: {"as_of": d, "indexes": {"tw50": {"name": "臺灣50", "etfs": ["0050"], "next": {"review": "2027-03"}, "history": [{"review": r} for r in h]}}}
    got = _one("config/index_reviews.json", ix("2026-12-14", ["2026-09"]), ix("2026-12-18", ["2026-12", "2026-09"]), ix("2026-12-21", ["2026-09", "2026-06"]))
    assert {h["review"] for h in got["indexes"]["tw50"]["history"]} == {"2026-12", "2026-09", "2026-06"} and got["as_of"] == "2026-12-21"


def test_without_common_ancestor_falls_back_to_whole_file():
    P = "data/etf_upcoming.json"
    a, b = UP([("A基金", None, "x")], d="2026-12-20"), UP([("B基金", None, "x")], d="2026-12-21")
    assert _one(P, None, a, b) == b and _one(P, None, b, a) is None


def test_workflow_uses_it():
    y = (ROOT / ".github" / "workflows" / "daily.yml").read_text(encoding="utf-8")
    assert 'python3 scripts/merge_channel.py "$REF"' in y and 'REF=$(git rev-parse "$REF")' in y and "/tmp/hp_new.json" not in y
