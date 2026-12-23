"""宇宙策略計算（arm/lab/cosmos.py）：和逐日直接算的版本比對；截掉後面的資料，前面的部位一模一樣（沒有用到未來的資料）。"""
import bisect
import json
from datetime import date

import numpy as np
import pytest

from arm.lab import cosmos as C
from arm.lab import cosmospec as S
from arm.lab import tilt as TL


@pytest.fixture(scope="module")
def world():
    D = TL.load_carry()
    A = {a: C.asset(a, D) for a in S.ASSETS}
    end = min(A[a]["cal"][-1] for a in A)
    U = [d for d in C.union(A) if d <= end]
    return D, A, U, C.trend_w(A, U), C.pull_w(A, U)


def test_bond_par_and_move():
    # 殖利率不變＝只賺票息；殖利率升 1 個百分點，10 年期（5% 票面）約跌 7.4%
    assert abs(C.bond_px(0.05, 0.05, 10) - 1) < 1e-12
    assert abs(C.bond_px(0.06, 0.05, 10) - 0.9256) < 1e-4
    r = C.bond_ret(["2026-01-05", "2026-01-06"], np.array([0.05, 0.05]))
    assert abs(r[1] - 0.05 / 365) < 1e-6


def test_bond_tracks_ief():
    """公債報酬是用殖利率算的：和 iShares 7～10 年期公債 ETF（價格）每天的漲跌要幾乎同步。"""
    from arm.lab import heatdata as HD
    q = HD.load("ief")
    A = C.asset("bond")
    r = dict(zip(A["cal"], A["tot"]))
    ds = [d for d in sorted(q) if d in r]
    a = np.array([r[d] for d in ds[1:]])
    b = np.array([q[y] / q[x] - 1 for x, y in zip(ds, ds[1:])])
    assert len(ds) > 5000 and np.corrcoef(a, b)[0, 1] > 0.9


def test_trend_direct(world):
    """隨機挑 40 個決定日，趨勢引擎的目標用最直接的寫法重算（不動的門檻另外照規則走一遍）。"""
    _, A, U, wt, _ = world
    ends = C.week_ends(U)
    cur = {a: 0.0 for a in A}
    want = {}
    for u in ends:
        d = U[u]
        t = {}
        for a in A:
            k = bisect.bisect_right(A[a]["cal"], d) - 1
            if k < max(S.LOOKS):
                t[a] = 0.0
                continue
            x = A[a]["ex"][:k + 1]
            sc = S.BASE + (1 - S.BASE) * sum(np.prod(1 + x[-L:]) > 1 for L in S.LOOKS) / len(S.LOOKS)
            z = x[1:][::-1][:3000]
            q = (1 - 1 / (1 + S.VOL_COM)) ** np.arange(len(z))
            m = (q * z).sum() / q.sum()
            v = ((q * (z - m) ** 2).sum() / q.sum()) ** 0.5 * S.ANN ** 0.5
            t[a] = sc * min(S.CAP_ONE, S.VOL_T / v)
        g = sum(t.values())
        if g > S.CAP_TREND:
            t = {a: v * S.CAP_TREND / g for a, v in t.items()}
        n = {a: cur[a] if t[a] > 0 and abs(t[a] - cur[a]) < S.BUFFER else t[a] for a in A}
        cur = n if sum(n.values()) <= S.CAP_TREND + 1e-12 else t
        want[u] = dict(cur)
    rng = np.random.default_rng(1)
    for u in rng.choice([e for e in ends if e < len(U) - 12], 40, replace=False):
        nx = ends[ends.index(u) + 1]
        for j, a in enumerate(A):
            k = bisect.bisect_right(A[a]["cal"], U[u])
            i = bisect.bisect_left(U, A[a]["cal"][k])
            if i <= nx:
                assert abs(wt[i, j] - want[u][a]) < 1e-9, (U[u], a)


def test_no_peek(world):
    """截在主要期間的 30%、70%、97%：截點以前的部位和完整資料逐日相同。"""
    D, A, U, wt, wp = world
    lo = bisect.bisect_left(U, S.START)
    for f in (0.3, 0.7, 0.97):
        n = lo + int((len(U) - lo) * f)
        B = {}
        for a, v in A.items():
            k = bisect.bisect_right(v["cal"], U[n])
            B[a] = {"cal": v["cal"][:k], "ex": v["ex"][:k], "tot": v["tot"][:k], "px": None if v["px"] is None else v["px"][:k]}
            if "X" in v:
                B[a]["X"] = {x: (y if isinstance(y, str) else y[:k]) for x, y in v["X"].items()}
        V = U[:n + 1]
        t2, p2 = C.trend_w(B, V), C.pull_w(B, V)
        assert np.array_equal(t2, wt[:n + 1]) and np.array_equal(p2, wp[:n + 1]), f


def test_run_direct(world):
    """淨值逐日直接算（只算最後 1,500 天）。"""
    D, A, U, wt, wp = world
    w = wt + wp
    E, cash = C.on_union(A, U, "ex"), C.cash_ret(U, D)
    roll = np.array([S.ROLL[a] for a in S.ASSETS], float)
    lo = len(U) - 1500
    q = C.run(w, E, cash, roll, lo)
    eq = 1.0
    for u in range(lo + 1, len(U)):
        g = 0.0
        for j, a in enumerate(S.ASSETS):
            k = bisect.bisect_left(A[a]["cal"], U[u])
            if k < len(A[a]["cal"]) and A[a]["cal"][k] == U[u]:
                g += w[u - 1, j] * A[a]["ex"][k]
            g -= abs(w[u, j] - w[u - 1, j]) * S.COST + w[u - 1, j] * 2 * S.COST * S.ROLL[a] / S.ANN
        eq *= 1 + g + S.CASH_ON * cash[u]
    s = C.stats(q["r"], q["ex"], U, lo, len(U) - 1)
    assert abs(s["x"] / eq - 1) < 1e-9
    assert (date.fromisoformat(U[-1]) - date.fromisoformat(U[lo])).days / 365.25 == pytest.approx(s["yrs"], abs=0.01)


def test_caps(world):
    _, _, _, wt, wp = world
    assert wt.max() <= S.CAP_ONE + 1e-9 and wp.sum(1).max() <= S.CAP_PULL + 0.35   # 休市錯開的幾天可能多一點
    assert (wt >= 0).all() and (wp >= 0).all()


def test_foreign_pull_same_rule(world):
    """別的國家用的拉回規則和總經策略頁同一套：拿 S&P 500 跑兩種寫法，1990 年以後的部位要一樣。"""
    _, A, _, _, _ = world
    X = A["spx"]["X"]
    a, b = C.pull_state("spx", X), C.pull_state("spx0", X)
    k = bisect.bisect_left(X["cal"], "1990-03-01")
    assert np.array_equal(a[k:], b[k:]) and a[k:].sum() > 500
