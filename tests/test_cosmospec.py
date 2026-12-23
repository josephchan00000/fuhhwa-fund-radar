"""宇宙策略規格鎖定（arm/lab/cosmospec.py VER 2，2026-12-23）：看過結果之後不准改，要改＝VER＋1、改這裡、原因寫進 docs/lab_cosmos_plan.md。"""
import hashlib

from arm.lab import cosmospec as S


def test_locked():
    keys = [k for k in vars(S) if k.isupper()]
    s = repr([(k, getattr(S, k)) for k in sorted(keys)])
    assert (S.VER, hashlib.sha256(s.encode()).hexdigest()[:16]) == (2, "c943272818831530")


def test_shape():
    assert set(S.EQ) < set(S.ASSETS) and S.CAP_TREND + S.CAP_PULL == 2.0
    assert {*S.FRESH, *S.FRESH2, "gold"} == set(S.FRESH_YH) and S.FRESH2_MIN <= len(S.FRESH2)
    assert (S.LOOKS in S.GRID["LOOKS"]) and (S.VOL_T in S.GRID["VOL_T"]) and (S.CAP_TREND in S.GRID["CAP_TREND"]) and (S.BASE in S.GRID["BASE"])


def test_live_spec_locked():
    from arm.lab import cosmoslivespec as L
    assert (L.LIVE_VER, L.LIVE_DATE, L.BASE, L.CHECK, L.RESERVE, L.MAIN_RES, L.STOP_X) == (1, "2026-12-23", "2026-12-23", 63, (0.1, 0.2), 0.2, 1.5)
