"""盤前自動挑版本規格（pmautospec VER 1）鎖定：改任何常數都要 VER＋1 並更新這裡（docs/lab_premarket_plan.md 第 18 節）。"""
from arm.lab import pmautospec as S


def test_spec_locked():
    assert S.VER == 1 and S.SPEC_DATE == "2026-12-09"
    assert S.fingerprint() == "19768df14df09f95"
    assert S.N == 20 and S.HYST == 0.05 and S.ALPHA == 0.2


def test_candidates_include_live():
    assert S.LIVE_PT in S.pt_ids() and S.LIVE_RG in S.rg_ids()
    assert len(S.pt_ids()) == len(set(S.pt_ids())) == 10
    assert len(S.rg_ids()) == len(set(S.rg_ids())) == 12
    assert S.name("b1.0") == "漲跌照算" and S.name("b0.8+") == "漲跌算 8 成＋修最近偏差"
