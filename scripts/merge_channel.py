#!/usr/bin/env python3
"""分支上的三個資料檔 → main（daily.yml 併檔段用；只有這三個檔走自動通道，程式碼一律不從這裡進 main）。

三方合併：共同祖先（分支從 main 分出去、或最後一次合併 main 的那一版）、main 現在、分支現在，逐筆比：
只有分支改過的才帶進來，main 之後改的留著；兩邊都改同一格＝分支的（剛推上來的那次）。
2026-12-23 前是整份覆蓋、只比日期或筆數：舊分支把 main 的 not_tracked 洗掉過（2026-09-23），同一天兩邊都改也會蓋掉一邊。
拿不到共同祖先（API 失敗）→ 兩邊的都留、同一格用分支的（分支刪掉的這次不會刪）。檢查沒過、清單裡有重複＝main 那份原樣不動。

用法：python3 scripts/merge_channel.py <分支 ref>
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
_NO = object()


KEYS = ("code", "name", "review")


def _rows(v) -> bool:
    return isinstance(v, list) and all(isinstance(x, dict) and any(x.get(k) for k in KEYS) for x in v)


def _ids(*lists) -> list[dict]:
    """三份清單 → 三個 {編號: 那一筆}：代號或名稱一樣就是同一筆（一邊先補上代號，也還認得出是同一檔）。"""
    ix, out, n = {}, [], 0
    for v in lists:
        d: dict = {}
        for x in v if isinstance(v, list) else []:
            i = next((ix[k, x[k]] for k in KEYS if x.get(k) and (k, x[k]) in ix), None)
            if i is None:
                i, n = n, n + 1
            if i in d:
                raise ValueError(f"清單裡有重複的 {x.get('code') or x.get('name') or x.get('review')}")
            d[i] = x
            for k in KEYS:
                if x.get(k):
                    ix.setdefault((k, x[k]), i)
        out.append(d)
    return out


def merge3(b, o, t):
    """b＝共同祖先、o＝main、t＝分支。"""
    if t is o or t == o or t == b:
        return o
    if o == b:
        return t
    if o is _NO or t is _NO:                    # 一邊刪、另一邊改 → 留改過的
        return t if o is _NO else o
    if isinstance(o, dict) and isinstance(t, dict):
        b = b if isinstance(b, dict) else {}
        out = {k: merge3(b.get(k, _NO), o.get(k, _NO), t.get(k, _NO)) for k in [*o, *(k for k in t if k not in o)]}
        return {k: v for k, v in out.items() if v is not _NO}
    if _rows(o) and _rows(t) and (b is _NO or _rows(b)):
        return list(merge3(*_ids(b, o, t)).values())
    return t


def _ck_upcoming(d, cur):
    assert d["items"] and all(i.get("name") and i.get("issuer") and (i.get("list_date") or i.get("raise_start") or i.get("raise_hint"))
                              for i in d["items"]), "條目缺名稱、投信或時程"


def _n(d):
    return sum(1 for v in d["profiles"].values() if isinstance(v, dict) and v.get("intro"))


def _ck_profiles(d, cur):
    assert d["profiles"] and _n(d) >= _n(cur), f"有簡介的筆數 {_n(d)} 比 main 的 {_n(cur)} 少"


def _ck_index(d, cur):
    assert d["indexes"] and all(v.get("name") and v.get("etfs") for v in d["indexes"].values()), "指數缺名稱或 ETF"


FILES = {"data/etf_upcoming.json": _ck_upcoming, "config/holding_profiles.json": _ck_profiles, "config/index_reviews.json": _ck_index}


def one(path: str, ck, base: str | None, cur: str, new: str) -> str | None:
    """三份原文 → 要寫的內容；None＝不動 main 那份（檢查沒過丟 AssertionError 等例外）。"""
    o, t = json.loads(cur), json.loads(new)
    if base is None and str(t.get("as_of") or "") < str(o.get("as_of") or ""):
        return None
    m = merge3({} if base is None else json.loads(base), o, t)
    if o.get("as_of") and m is not o:
        m = {**m, "as_of": max(str(o["as_of"]), str(m.get("as_of") or ""))}
    if m == o:
        return None
    ck(m, o)
    if m == t:
        return new
    return json.dumps(m, ensure_ascii=False, indent=2 if cur[:4] == '{\n  ' else 1) + ("\n" if cur.endswith("\n") else "")


def _git(*a) -> str:
    return subprocess.run(["git", *a], cwd=ROOT, check=True, capture_output=True, text=True).stdout


def _base(ref: str) -> str | None:
    try:
        sha, main = _git("rev-parse", ref).strip(), _git("rev-parse", "HEAD").strip()
        r = subprocess.run(["gh", "api", f"repos/{os.environ['GITHUB_REPOSITORY']}/compare/{main}...{sha}", "--jq", ".merge_base_commit.sha"],
                           check=True, capture_output=True, text=True, timeout=60).stdout.strip()
        _git("fetch", "-q", "--depth=1", "--no-write-fetch-head", "origin", r)
        return r
    except Exception as e:                      # noqa: BLE001 —— 拿不到就兩邊都留
        print(f"  ⚠ 拿不到共同祖先（{str(e)[:120]}）——這次兩邊的都留")
        return None


def main(argv: list[str]) -> int:
    ref, base = _git("rev-parse", argv[0]).strip(), None
    base = _base(ref)
    for path, ck in FILES.items():
        try:
            if _git("ls-tree", ref, "--", path)[:6] != "100644":      # 沒有這個檔、或不是一般檔（符號連結）
                continue
            old = _git("show", f"{base}:{path}") if base else None
            txt = one(path, ck, old, (ROOT / path).read_text(encoding="utf-8"), _git("show", f"{ref}:{path}"))
        except Exception as e:                  # noqa: BLE001 —— 壞檔不擋整輪，main 那份不動
            print(f"  ⚠ {path} 沒有併（{type(e).__name__}: {str(e)[:160]}）——保留 main 現有版")
            continue
        if txt is None:
            print(f"  · {path}：分支沒有 main 還沒有的改動")
            continue
        (ROOT / path).write_text(txt, encoding="utf-8")
        print(f"  併入 {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
