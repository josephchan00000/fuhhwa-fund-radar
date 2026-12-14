"""c012 成交量異常放大（Gervais, Kaniel & Mingelgrin 2001「高成交量報酬溢酬」，大型股）。

每個月最後一個交易日收盤，合格股票看「最近 w 個交易日（含當天）的平均每日成交量」，和再往前 r 個交易日的每日成交量比：
分數＝那 r 天裡成交量比它低的天數占比（0～1；w＝1、r＝49 就是原論文「當天成交量在自己 50 天裡排第幾」的做法）。
分數高的先買（成交量相對自己平常放大最多的），抱到下一個月底（約 20 個交易日，原論文看之後 20 天的報酬）。
成交量用面板的 P.s[代號]["v"]；成交量是 0 或沒有的日子不算（停牌），參考期有成交量的日子少於八成、
或最近 w 天有任一天沒有成交量就不排。只用到第 t 天以前的成交量。
"""
from .. import bt3s
from .. import packtest as PT


def rows(P, E, b, codes, p, F):
    w, r = int(p["w"]), int(p["r"])
    need = int(r * 0.8)

    def score(c, t):
        if t < w + r:
            return None
        v = P.s[c]["v"]
        rec = [v[i] for i in range(t - w + 1, t + 1)]
        if any(not x or x <= 0 for x in rec):
            return None
        ref = [v[i] for i in range(t - w - r + 1, t - w + 1) if v[i] and v[i] > 0]
        if len(ref) < need:
            return None
        m = sum(rec) / w
        return sum(1 for x in ref if x < m) / len(ref)

    return bt3s.rows_at(P, E, b, codes, PT._month_ends(P.cal), score)
