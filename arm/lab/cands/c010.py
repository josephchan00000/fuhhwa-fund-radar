"""c010 單日最大漲幅低（Bali, Cakici & Whitelaw 2011「彩券型股票」，大型股）。

每個月最後一個交易日收盤，合格股票依「過去 n 個交易日（含當天）裡漲最多的 k 天日報酬平均」排序，
最低的先買（規格 pick 的 asc），抱到下一個月底。報酬用還原權息後的收盤（P.s[代號]["c"]）的簡單日報酬；
窗口內有報酬的日子少於八成、或少於 k 天就不排。只用到第 t 天以前的收盤。
原論文 n＝一個月、k＝1（另列 k＝5 的穩健版）；台股有漲跌幅限制（2015-06 前 7%、之後 10%），很多股票一個月的最大漲幅
都卡在漲停、分不出高低（Hung & Yang 2018），所以原本那一組用 k＝5。
"""
from .. import bt3s
from .. import packtest as PT


def rows(P, E, b, codes, p, F):
    n, k = int(p["n"]), int(p["k"])
    need = max(k, int(n * 0.8))

    def score(c, t):
        if t < n:
            return None
        cl = P.s[c]["c"]
        r = []
        for i in range(t - n + 1, t + 1):
            a, z = cl[i - 1], cl[i]
            if a and z:
                r.append(z / a - 1.0)
        if len(r) < need:
            return None
        top = sorted(r, reverse=True)[:k]
        return sum(top) / k

    return bt3s.rows_at(P, E, b, codes, PT._month_ends(P.cal), score)
