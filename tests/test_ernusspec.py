"""美股財報季規格鎖定（arm/lab/ernusspec.py）：改規格＝VER＋1，這支測試跟著改。"""
from arm.lab import ernusspec as S


def test_spec_locked():
    assert S.VER == 3 and S.SPEC_DATE == "2026-12-24"
    assert S.fingerprint() == "e3d264b69432"
