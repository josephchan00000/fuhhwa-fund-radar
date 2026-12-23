"""新飆股（N8）的歷史成績不是一個數字，是一個範圍 → reports/N8_range.json（選股頁、全部策略、交易計畫讀它；規則不因為這個改）。

只抱 8 檔，名單差一點、買到的就不一樣。所以算 100 次：每年的規則用兩種來源（W7 當初找的、2026-12-23 換成官方行情後重找的），
各把名單隨機拿掉一成 50 次（「上名單第幾週」照沒拿掉以前的算），照原本的買法跑完；交易計畫（core.scenario 的 plan）也用同樣 100 條帳各算一次，
報酬排中間的那一次整份留著（mid）給頁面用。
只描述，不拿來挑做法。經過與結果：../docs/lab_boom_v2_plan.md 第 12 節。

    python3 scripts/run_n8_range.py --part 0..3      （一份 25 次、約 1.5 分鐘，一份約 3.5 GB，同時最多跑 3 份）
    python3 scripts/run_n8_range.py --merge          （四份都在才寫檔）
    python3 scripts/run_n8_range.py --rules 檔案     （換一份「重找的規則」：run_w7.py 的 W7_results.json）
"""
from __future__ import annotations

import argparse
import json
import statistics as st
import sys
import tempfile
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parents[1])]

import run_w7 as W7  # noqa: E402
import run_w10 as W10  # noqa: E402

OUT = W10.REPORTS / "N8_range.json"
TMP = Path(tempfile.gettempdir()) / "n8_range"
DROP, N = 0.10, 25
PARTS = (("old", 11), ("old", 12), ("new", 11), ("new", 12))


def load() -> dict:
    return json.loads(OUT.read_text("utf-8")) if OUT.exists() else {}


def write(doc: dict) -> None:
    OUT.write_text("{" + ",\n".join(f"{json.dumps(k)}:{json.dumps(v, ensure_ascii=False, separators=(',', ':'))}" for k, v in doc.items()) + "}\n", "utf-8")


def plan_runs(navs: list[dict]) -> list[dict]:
    from arm.lab import candrun as R, core as CO, corespec as S
    X = R.tw_plan_parts()
    g, T, out = X["g"], X["T"], []
    for doc in navs:
        r = CO.boom_sleeve(X["cal"], X["rf"], doc)["r"]
        p = CO.scenario("plan", "tw", X["cal"], X["px"], X["tot"], X["rf"], X["F"], X["pa"], X["pb"], S.COST["tw"], sl=g * r + (1 - g) * X["star"],
                        inpos=np.ones(T, dtype=bool), swc=np.zeros(T), c_stk=S.COST["tw_stk"], sleeve=f"{S.BOOM_BOOK}+star")
        out.append(p)
    return out


def part(k: int) -> None:
    src, seed = PARTS[k]
    P = W10.prep(w7r={"folds": [{"lab": "R60", **f} for f in load()["rules"]]} if src == "new" else None)
    pick = json.loads((W10.REPORTS / "W10_results.json").read_text("utf-8"))["pick"]
    from arm.lab import ks
    bench = ks.tw_bench()
    rng, full, rows, navs, lag = np.random.default_rng(seed), P["mask"], [], [], []
    for _ in range(N):
        res = W10.run(P["ctx"], full & (rng.random(full.shape) >= DROP), P["wk"], W10.pick_g(pick), W10.S.START, seen=full)
        c, eq = W7.curve_stats(res.equity), res.equity.dropna()
        ex = res.exposure.reindex(eq.index).ffill().fillna(0.0)
        rows.append([c["cagr"]["all"], c["mdd"]["all"]])
        navs.append({"d": [str(d.date()) for d in eq.index], "nav": [float(v / eq.iloc[0]) for v in eq.values], "x": [float(v) for v in ex.values]})
        lag.append(ks.bounds_of(navs[-1]["d"], navs[-1]["nav"], bench)["dd_bt"])
    TMP.mkdir(exist_ok=True)
    (TMP / f"{k}.json").write_text(json.dumps({"last": navs[0]["d"][-1], "boom": rows, "plan": plan_runs(navs), "lag": lag}), "utf-8")
    print(f"第 {k} 份（{src}、{seed}）{len(rows)} 次", flush=True)


def spread(rows: list, bench: float) -> dict:
    y, m = sorted(r[0] for r in rows), sorted(r[1] for r in rows)
    n = len(y)
    q = lambda v: [round(v[n // 10], 4), round(st.median(v), 4), round(v[n * 9 // 10], 4)]  # noqa: E731
    return {"cagr": q(y), "mdd": q(m), "beat": sum(x > bench for x in y)}


def merge() -> None:
    from arm import clock
    D = [json.loads((TMP / f"{k}.json").read_text("utf-8")) for k in range(len(PARTS))]
    core = json.loads((HERE.parents[1] / "data" / "lab" / "core_research.json").read_text("utf-8"))["mk"]["tw"]["sc"]["plan"]
    lag = sorted(x for d in D for x in d["lag"])                                      # 落後大盤最深（熔斷看的那個數字）
    runs = sorted((p for d in D for p in d["plan"]), key=lambda p: p["plan"]["cagr"])
    doc = {"made": clock.today_tw().isoformat(), "last": D[0]["last"], "n": sum(len(d["boom"]) for d in D), "drop": DROP,
           "boom": spread([r for d in D for r in d["boom"]], core["boom"]["hold"]["cagr"]),
           "plan": spread([(p["plan"]["cagr"], p["plan"]["mdd"]) for p in runs], core["hold"]["cagr"]), "lag": [round(lag[len(lag) // 10], 4), round(st.median(lag), 4), round(lag[len(lag) * 9 // 10], 4)],
           "mid": runs[len(runs) // 2], "rules": load()["rules"]}
    write(doc)
    print({k: doc[k] for k in ("last", "n", "boom", "plan", "lag")}, "超過熔斷線 48.8%：", sum(x > 0.488 for x in lag))


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--part", type=int, choices=range(len(PARTS)))
    ap.add_argument("--merge", action="store_true")
    ap.add_argument("--rules")
    a = ap.parse_args()
    if a.rules:
        F = json.loads(Path(a.rules).read_text("utf-8"))["folds"]
        write({**load(), "rules": [{"y": f["y"], "rules": [{"conds": r["conds"]} for r in f["rules"]]} for f in F if f["lab"] == "R60"]})
    if a.part is not None:
        part(a.part)
    if a.merge:
        merge()
