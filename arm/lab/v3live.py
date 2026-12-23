"""回測 v3 策略的每日名單與前瞻紀錄（docs/backtest_v3_plan.md 第 13 節；使用者：每條策略只取最強前 5 檔）。

列入本期操作（前 5 檔版本達 B）：中型／大型月營收驚喜、大型財報驚喜；中型財報驚喜前 5 檔是 C，只列觀察。
評級與樣本內外成績讀 data/lab/bt3_research.json（長歷史研究；資料或規則改了才重跑 scripts/run_bt3.py）。
名單、進出場日用每日資料（官方分片＋Yahoo）算——價格不含息，名單只用分數、市值、成交值，不受影響。
前瞻成績、持有路徑、策略熔斷用的淨值用含息的一份（bt3d.tr_panel，2026-12-22 起；和研究、對照的報酬指數同一個口徑），
頁面顯示的買賣價照舊是當時價。
前瞻起算 SINCE：之後形成的每一期都記（同一套資金帳戶算法，對同一批股票等權）。
名單以第一次到齊那天為準（data/lab/v3_lists.json，只增不改、只有 CI 寫回；2026-12-23 起）：資料沒到齊不出名單、上一期照抱；
之後晚報、重編的公司不會回頭換掉已經在抱的股票；買進日＝看得到名單之後的第一個開盤（2026-11、12 兩期月營收晚一兩天才進來，
頁面卻從期限隔天的開盤算成績）。
"""
from __future__ import annotations

import os
from datetime import date, timedelta

from . import bt3, bt3d, bt3s, health, store, trades
from . import packtest as PT

SINCE = "2026-10-15"
LISTS = "v3_lists.json"
OPEN_BY = "08:40"                     # 這個時間以前算好的名單趕得上當天開盤（部署約 1～2 分鐘）
FULL = 0.95                           # 一季有 EPS 的公司數到前一季的這個比例＝到齊（月營收用 collect.rev_full，同一個比例）
N = 5
HOLD3 = 60
UMIN = {"p7": 10, "p3": 20}
LIVE = [  # 鍵、來源、範圍、名稱、單位
    ("v7m", "p7", "M", "月營收驚喜（中型股）", "月"), ("v3l", "p3", "L", "財報驚喜（大型股）", "季"),
    ("v7l", "p7", "L", "月營收驚喜（大型股）", "月"), ("v3m", "p3", "M", "財報驚喜（中型股）", "季")]


def _td_on_or_after(d: str) -> str:
    from .strategy import trading_days_after
    return trading_days_after((date.fromisoformat(d) - timedelta(days=1)).isoformat(), 1)[0]


def _md(d: str) -> str:
    return f"{int(d[5:7])}/{int(d[8:10])}"


def _td_after(d: str, n: int) -> str:
    from .strategy import trading_days_after
    return trading_days_after(d, n)[-1]


def next_rev_form(after: str) -> str:
    """下一個月營收形成日＝下個月 10 日當天或之後的第一個交易日（遇假日順延）。"""
    y, m = int(after[:4]), int(after[5:7]) + 1
    if m > 12:
        y, m = y + 1, 1
    return _td_on_or_after(f"{y:04d}-{m:02d}-10")


def next_eps_form(last_q: str) -> tuple[str, str]:
    """最新一季的下一季 → (季底, 形成日＝法定期限當天或之後的第一個交易日)。"""
    y, m = int(last_q[:4]), int(last_q[5:7])
    y, m = (y + 1, 3) if m == 12 else (y, m + 3)
    q = f"{y:04d}-{m:02d}-{ {3: 31, 6: 30, 9: 30, 12: 31}[m]:02d}"
    return q, _td_on_or_after(PT.deadline(q))


def _why(src: str, c: str, sc: float, ym: str | None, rev: dict, eps: dict, q: str | None) -> list[str]:
    if src == "p7":
        x = ((store.read("rev", ym) or {}).get("s") or {}).get(c) if ym else None
        out = [f"{int(ym[5:7])} 月營收年增 {x[1]:.0f}%" if x and x[1] is not None else None,
               f"成長幅度是過去一年平常起伏的 {sc:.1f} 倍"]
    else:
        e = eps.get(c) or {}
        py = PT._prev_year(q) if q else None
        out = [f"{q[:4]} 年第 {int(q[5:7]) // 3} 季 EPS {e[q]:.2f} 元（去年同季 {e[py]:.2f} 元）" if q and q in e and py in e else None,
               f"成長幅度是過去兩年平常起伏的 {sc:.1f} 倍"]
    return [x for x in out if x]


def _lacking(src: str, key: str | None, eps: dict) -> str | None:
    """那一期要用的月營收（key＝年月）／單季 EPS（key＝季底）還沒到齊 → 「11 月營收」；到齊＝None。"""
    if not key:
        return "資料"
    if src == "p7":
        from .collect import rev_full
        return None if rev_full(key) else f"{int(key[5:7])} 月營收"
    n = lambda q: sum(q in e for e in eps.values())       # noqa: E731
    y, m = int(key[:4]), int(key[5:7]) - 3
    pq = f"{y:04d}-{m:02d}-{ {3: 31, 6: 30, 9: 30}[m]:02d}" if m else f"{y - 1:04d}-12-31"
    return None if n(key) >= FULL * n(pq) else f"第 {int(key[5:7]) // 3} 季財報"


def _seen(cal: list[str], at: str) -> int:
    """名單 at（YYYY-MM-DD HH:MM）算好 → 最後一個「隔天開盤趕得上買」的交易日索引（趕得上當天開盤的算前一個交易日）。"""
    import bisect
    return (bisect.bisect_left if at[11:16] < OPEN_BY else bisect.bisect_right)(cal, at[:10]) - 1


def settle(k: str, src: str, rows: list, cal: list, key_of: dict, eps: dict, lists: dict, stamp: str) -> tuple[list, dict | None, bool]:
    """SINCE 以後的各期改用存下來的名單 → ([(t2, x, 分數, 形成日索引, 名單)], 還在等資料的那一期, 有沒有新記的)。
    t2＝實際能照做的決定日（隔天開盤買）；x＝月營收是下一期的 t2、財報是買進起第 HOLD3 個交易日。只有最後一期可以新記。"""
    L, out, wait, new = lists.setdefault(k, {}), [], None, False
    day = stamp[:10] > cal[-1] and stamp[11:16] >= OPEN_BY and _td_on_or_after(stamp[:10]) == stamp[:10]
    for t, x, sc in rows:
        d = cal[t]
        if d < SINCE:
            out.append([t, x, sc, t, None])
            continue
        r = L.get(d)
        if r is None:
            if t != rows[-1][0]:
                continue
            why = _lacking(src, key_of.get(t), eps) or ("今天收盤的資料" if day else None)      # 今天已經開盤、收盤還沒進來：收盤後才記（買進日才不會先寫今天、晚上又改成隔天）
            if why:
                wait = {"d": d, "why": why}
                continue
            if len(sc) < UMIN[src]:
                continue
            r = L[d] = {"at": stamp, "n": len(sc), "p": [[c, round(sc[c], 2)] for c in sorted(sc, key=lambda c: (-sc[c], c))[:N]]}
            new = True
        t2 = max(t, _seen(cal, r["at"]))
        out.append([t2, t2 + HOLD3 if t2 + HOLD3 < len(cal) else None, sc, t, r])
    if src == "p7":                                       # 換股：下一期看得到名單才換（還在等＝上一期照抱）
        for a, b in zip(out, out[1:] + [None]):
            a[1] = b[0] if b else None
    return out, wait, new


def live_panel(DL):
    """每天的資料（analyze.Data）做成 packtest.Px 面板：市值口徑同研究（最近一個月底的官方收盤 × 發行股數，
    每日官方分片補快照、不發請求）。新策略候選試用中的每週紀錄（candrun.forward）也用這一個。"""
    from .collect import yh_codes, yhl_codes
    iss = DL.issued()
    stock = lambda c: len(c) == 4 and c.isdigit() and not c.startswith("0")
    P = PT.Px(DL, [c for c in sorted(set(yh_codes()) | set(yhl_codes())) if stock(c)], iss)
    from . import v3data
    try:
        v3data.me_from_mkt()
    except Exception:                                     # noqa: BLE001 —— 補不到就用既有快照
        pass
    snaps = bt3d.month_end_caps()
    sd = [d for d, _ in snaps]
    import bisect
    kof = [bisect.bisect_right(sd, d) - 1 for d in P.cal]
    for c in P.codes:
        P.cap[c] = [snaps[k][1].get(c) if k >= 0 else None for k in kof]
    P._el = {}
    return P


def run(DL, names: dict | None = None) -> dict:
    """→ {鍵: {名單、進出場日、前瞻成績、研究成績與評級}}；研究檔不存在時回 {}（頁面不顯示這幾條）。"""
    res = store.read_json("bt3_research.json", {}) or {}
    R = {r["k"]: r for r in res.get("rows") or []}
    if not R:
        return {}
    names = names or DL.names
    P = live_panel(DL)
    A = bt3d.tr_panel(P)                                  # 含息：算報酬用
    K = getattr(P, "mul", None) or {}
    m_at = lambda c, i: K[c][i] if c in K else 1.0        # noqa: E731
    paid = lambda c, i, opn=True: (lambda x: x and x / m_at(c, i))(P.s[c]["o" if opn else "c"][i])   # noqa: E731 —— 顯示用：當時的成交價
    moved = lambda c, a, z: abs(m_at(c, a) / m_at(c, z) - 1) > 1e-6      # noqa: E731 —— 這段期間減資、變更面額或配股過
    dev = trades.load_ev()                                # 除權息（逐筆交易列出來、和還原倍數核對）
    E = bt3.Elig(P)
    rev = PT.load_rev()
    eps = bt3d.load_eps()
    cal, T = P.cal, P.T
    trq = (store.read_json("v3_tr.json", {}) or {}).get("q") or {}
    from .. import clock
    lists, stamp, newly = store.read_json(LISTS, {}, strict=True) or {}, clock.stamp_tw(), False
    if not lists:                                         # 檔案不見就當成錯（analyze 會把這幾條標成算不出來）：不出聲地重新起算，買進日與成績都會變
        raise RuntimeError(f"data/lab/{LISTS} 不見了——從 git 還原，不要重新產生")
    out = {}
    for k, src, b, name, unit in LIVE:
        r = R.get(k)
        if not r:
            continue
        rows = (bt3s.p7_rows(P, E, b, P.codes, rev) if src == "p7" else bt3s.p3_rows(P, E, b, P.codes, eps, HOLD3))
        ym_of = dict(PT.rev_forms(cal)) if src == "p7" else {}
        qs = sorted({q for e in eps.values() for q in e}) if src == "p3" else []
        q_of = {}
        for q in qs:
            t = PT.form_after_deadline(cal, PT.deadline(q))
            if t is not None:
                q_of[t] = q
        got, wait, new = settle(k, src, rows, cal, ym_of if src == "p7" else q_of, eps, lists, stamp)
        newly |= new
        # 前瞻：起算日之後形成、已到出場日的各期（逐筆紀錄給策略頁「逐筆交易」，每日資料的價格就是當時價）
        done = [r for r in got if r[4] and r[1] is not None]
        fwd_rows = [(t, x, sc) for t, x, sc, _, _ in done]
        pk = [(t, x, [c for c, _ in r["p"] if c in A.s]) for t, x, _, _, r in done]
        form_of = {t: f for t, _, _, f, _ in got}         # 決定日 → 照規則的形成日（查那一期的營收月份、季別）
        psc = {t: {**sc, **dict(r["p"])} for t, _, sc, _, r in done}
        flog: list = []
        inf0 = trades.info_p7(cal) if src == "p7" else trades.info_p3(cal, eps)
        inf = lambda c, t, g=inf0, fo=form_of: g(c, fo.get(t, t))      # noqa: E731
        fu = bt3.vs_ew(bt3.account(A, pk, b, log=flog), bt3s._ew(A, b, fwd_rows, pk)) if pk else []
        ftr = trades.build(cal, pk, fu, flog, b, [trq.get(d) for d in cal],
                           px=paid, scores=psc,
                           info=inf, fw_from=SINCE, roll=src == "p7",
                           divs=lambda c, a, z: trades.divs_in(dev, c, a, z)) if pk else None
        # 策略健檢（docs/lab_selfopt_plan.md）：前瞻逐筆（含進場特徵）與每期一批的持有路徑；analyze.run 取走、不進頁面
        hl = health.from_account(A, pk, flog, b, scores=psc, fw_from=SINCE) if pk \
            else {"tr": [], "bk": []}
        fs = bt3.sel_stats(fu) if fu else {"n": 0}
        fwd = {"n": fs.get("n", 0), "xe": fs.get("xe"),
               "units": [{"d": u["d"], "out": cal[u["x"]] if u.get("x") is not None and u["x"] < T else None,
                          "r": round(u["r"], 2), "xe": round(u["xe"], 2), "mk": _tr_ret(trq, cal, u.get("t"), u.get("x"))}
                         for u in fu if u.get("xe") is not None]}
        # 本期：最後一個還沒出場的形成日
        cur = next((x for x in reversed(got) if x[1] is None and x[4]), None)
        now = None
        if cur:
            t, _, _, form, rec = cur
            sc, fd = dict(rec["p"]), cal[form]
            if rec["p"]:
                ent = cal[t + 1] if t + 1 < T else _td_after(cal[t], 1)
                if src == "p7":
                    out_d = _td_after(cal[-1], 1) if wait else next_rev_form(fd)       # 新一期還在等營收：等到了才換
                else:
                    out_d = _td_after(ent, HOLD3 - 1)
                picks = []
                for c in sc:
                    if c not in P.s:                      # 股票池裡找不到（剛下市、資料缺）：照樣列著，不能讓整條策略算不出來
                        picks.append({"c": c, "n": names.get(c, c), "sc": round(sc[c], 2), "entry": None, "now": None, "now_r": None,
                                      "cap": 0, "why": _why(src, c, sc[c], ym_of.get(form), rev, eps, q_of.get(form))})
                        continue
                    s = P.s[c]
                    o = paid(c, t + 1) if t + 1 < T else None
                    last = P.close_on_or_before(c, T - 1, t)
                    ao, al = A.s[c]["o"][t + 1] if t + 1 < T else None, A.close_on_or_before(c, T - 1, t)
                    picks.append({"c": c, "n": names.get(c, c), "sc": round(sc[c], 2), "entry": o, "now": last,
                                  "now_r": round((al / ao - 1) * 100, 2) if ao and al else None,
                                  "cap": round((P.cap[c][t] or 0) / 1e8), "why": _why(src, c, sc[c], ym_of.get(form), rev, eps,
                                                                                     q_of.get(form))
                                  + ([PT.unit_note(s["o"][t + 1] / m_at(c, T - 1))] if o and moved(c, t + 1, T - 1) else [])})
                now = {"d": fd, "ent": ent, "out": out_d, "n_uni": rec["n"], "picks": picks,
                       "entered": t + 1 < T, "ym": ym_of.get(form), "q": q_of.get(form)}
                if t > form:
                    now["late"] = f"名單 {_md(rec['at'])} 才到齊，{_md(ent)} 開盤買進（照規則是 {_md(_td_after(fd, 1))}）；開盤漲停買不到就不買"
        nxt = None
        if src == "p7":
            nf = now["out"] if now else _td_after(cal[-1], 1) if wait else next_rev_form(cal[-1])
            nxt = {"d": nf, "ent": _td_after(nf, 1)}
        elif qs:
            q, nf = next_eps_form(qs[-1])
            if not wait and nf <= cal[-1]:                # 那一季一家都還沒進來：p3_rows 連那一期都沒有
                wait = {"d": nf, "why": _lacking(src, q, eps)}
            elif wait:
                q = qs[-1]
            nf = _td_after(cal[-1], 1) if wait else nf
            nxt = {"d": nf, "ent": _td_after(nf, 1), "q": q}
        if nxt and wait:
            nxt["wait"] = f"{_md(wait['d'])} 那一期要等{wait['why']}到齊才有名單"
        if now and now["entered"]:                      # 這一期的一批：當期第一天開盤起算的路徑（同後台「持有中」）
            hl["now"] = {"d": now["d"], "j": cur[0] + 1,
                         "p": health.basket(lambda c: A.s[c], [x["c"] for x in now["picks"] if x["c"] in A.s], cur[0] + 1, T - 1)}
        if now and now["entered"]:                      # 這一期還沒到出場日：逐筆表列「持有中」
            ftr = ftr or {"per": [], "tr": [], "chk": {}}
            ftr["cur"] = {"d": now["d"], "nu": now["n_uni"]}
            for i, x in enumerate(now["picks"]):
                if x.get("entry"):
                    ftr["tr"].append({"c": x["c"], "d": now["d"], "bd": now["ent"], "bp": round(x["entry"], 2), "sd": cal[-1],
                                      "sp": None if x.get("now") is None else round(x["now"], 2), "r": x.get("now_r"),
                                      "hd": T - 1 - cur[0], "rk": i + 1, "st": "open", "fw": True, "sc": x.get("sc"),
                                      "info": inf(x["c"], cur[0]), "kc": trades.cut_in(PT.units(), x["c"], cal[cur[0] + 1], cal[-1])})
        if k == "v3l":                                  # 策略熔斷（ks，ksspec VER 2）：財報驚喜（大型股）前瞻的逐日淨值
            try:
                from . import ks as KS
                lp = list(pk)
                if now and now["entered"] and cal[cur[0]] >= SINCE:
                    lp.append((cur[0], T - 1, [x["c"] for x in now["picks"] if x["c"] in A.s]))
                KS.LIVE["tw_v3l"] = KS.nav_from_account(A, lp, b, SINCE)
            except Exception as e:                      # noqa: BLE001 —— 算不出來：熔斷用上一次存下來的
                print(f"[ks] 財報驚喜前瞻淨值算不出來：{type(e).__name__}: {e}")
        out[k] = {"k": k, "src": src, "b": b, "name": name, "unit": unit, "since": SINCE, "res": r, "fwd": fwd,
                  "now": now, "next": nxt, "due": _due(src, cal, [(x[3],) for x in got]), "tr": trades.pack(ftr) if ftr else None,
                  "_hl": hl}
    if newly and os.environ.get("GITHUB_ACTIONS") == "true":
        store.write_json(LISTS, lists)
    out["_ctx"] = (P, E)                                  # 給 existing() 用，呼叫端取出後丟掉（不進頁面）
    return out


def _due(src: str, cal: list, rows: list) -> dict | None:
    """後台驗證「該出名單沒出」：最近一個「已過一個交易日以上」的形成日（月營收＝每月 10 日、財報＝季報期限，
    遇假日順延），以及那天有沒有產生名單。名單要等資料（營收、EPS）到齊才產生，資料沒進來就會缺這一期。"""
    T = len(cal)
    if T < 2:
        return None
    if src == "p7":
        fs = [t for t, _ in PT.rev_forms(cal) if t <= T - 2]
    else:
        y = int(cal[-1][:4])
        qs = [f"{yy:04d}-{mm:02d}-{dd:02d}" for yy in (y - 1, y) for mm, dd in ((3, 31), (6, 30), (9, 30), (12, 31))]
        fs = [t for q in qs if (t := PT.form_after_deadline(cal, PT.deadline(q))) is not None and t <= T - 2]
    if not fs:
        return None
    f = max(fs)
    return {"d": cal[f], "ok": any(x[0] == f for x in rows)}


def _tr_ret(q: dict, cal: list, t: int | None, x: int | None) -> float | None:
    """前瞻每期的同期大盤：加權報酬指數（含息）從決定日收盤到出場日收盤（%，同研究檔「過去照做」的口徑）；
    缺值往前找 10 個交易日，找不到回 None。"""
    def v(i):
        for k in range(i, max(i - 10, -1), -1):
            if k < len(cal) and q.get(cal[k]):
                return q[cal[k]]
        return None
    if t is None or x is None:
        return None
    a, b = v(t), v(x)
    return round((b / a - 1) * 100, 2) if a and b else None


def _sel(s: dict) -> dict:
    return {k: (round(v, 2) if isinstance(v, float) else v) for k, v in s.items() if k in ("n", "xe", "t", "pos", "drop5")}


def _pay(p: dict) -> dict:
    r = p.get("ratio")
    return {"n": p.get("n"), "win": None if p.get("win") is None else round(p["win"]), "m": None if p.get("m") is None else round(p["m"], 2),
            "ratio": None if r is None else (99.0 if r == float("inf") else round(r, 1)), "ok": bool(p.get("ok")), "path": p.get("path")}


def existing(ctx, strat: dict, grow: dict) -> dict:
    """既有策略（共識加碼、臺灣50 提前卡位、長線成長）用回測方法 v3 評級：新成本、對同一批股票、報酬型態。
    這幾條的資料從 2024～2025 才有，沒有樣本外；參數鄰近沿用原本（對加權指數）的 9 格（頁面標示）。"""
    P, E = ctx
    EWb = {b: bt3.ew_index(P, E, b) for b in bt3.BUCKET}
    ex = bt3s.existing_eval(P, EWb, {"strat": strat, "grow": grow})
    out = {}
    for k, r in ex.items():
        nb = r.get("nb_old") or None
        nb = nb if nb and nb.get("n") else None
        fw = r.get("fwd") or {"n": 0}
        g = bt3.grade3(r["sel"], r["pay"], r["x2"], nb, event=(k == "s3e"), fwd=fw)
        out["s3" if k == "s3e" else k] = {
            "sel": _sel(r["sel"]), "pay": _pay(r["pay"]), "x2": None if r.get("x2") is None else round(r["x2"], 2),
            "nb": {"n": nb.get("n"), "pos": nb.get("pos")} if nb else None, "grade": g["grade"],
            "why": [w for w in g["why"] if w != "樣本外尚未驗證"] +
                   (["沒有樣本外資料（資料從 2024～2025 開始；前瞻達標後代替）"] if "樣本外尚未驗證" in g["why"] else []),
            "fwd": _sel(fw), "by_b": r.get("by_b"), "unit": "次" if k == "s3e" else "筆"}
    return out
