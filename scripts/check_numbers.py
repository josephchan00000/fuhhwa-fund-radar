#!/usr/bin/env python3
"""高風險數字事實核對 CLI（SOP／CI 用）。

用法：TZ=Asia/Taipei python3 scripts/check_numbers.py [YYYY-MM-DD] [--strict]
掃描當日 5 份報告，抽「句內含日期」的高風險數字與官方 API 比對，並把結果寫入
data/factcheck.json（儀表板「資料更新時間」區顯示核對狀態）。

**發佈策略（2026-07-20 使用者指示：不可因防線過硬導致什麼都沒更新）**：
  預設一律 exit 0——🔴 不擋發佈，改走「照常發佈＋儀表板紅色警示＋主會話驗證時立即修正重推」。
  `--strict` 才會在 🔴 時 exit 1（僅供手動把關，CI 不用）。
  🟢 相符　🔴 不符（落檔＋警示）　⚪ 官方不可得（本 Claude 容器 proxy 擋 twse/taifex 屬正常）。
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from arm import clock, factcheck  # noqa: E402

OUT = ROOT / "data" / "factcheck.json"


def _prev_verified() -> bool:
    """既有落檔是否曾真的核對到官方值（🟢 或 🔴）——是則不可被「全 ⚪」結果覆寫。"""
    try:
        prev = json.loads(OUT.read_text(encoding="utf-8"))
    except Exception:
        return False
    return bool(prev.get("green") or prev.get("red"))


def run(day: str | None = None, strict: bool = False) -> int:
    d = day or f"{clock.today_tw():%Y-%m-%d}"
    files = [ROOT / "reports" / "usnews" / f"{d}_v1.md",
             ROOT / "reports" / "usnews" / f"{d}_v2.md",
             ROOT / "reports" / "twnews" / f"{d}.md",
             ROOT / "reports" / "macronews" / f"{d}.md",
             ROOT / "reports" / "macrocal" / f"{d}.md"]
    year = int(d[:4])
    items = []
    import re as _re
    from datetime import date as _date
    for fp in files:
        if not fp.exists():
            continue
        text = fp.read_text(encoding="utf-8")
        claims = factcheck.extract_claims(text, year, _date.fromisoformat(d))
        # 美股指數（費半等）句內常無日期——以報告頭部「對應(昨夜)(美股)交易日：YYYY/MM/DD」為錨
        m = _re.search(r"對應(?:昨夜)?(?:美股)?交易日：(\d{4})/(\d{2})/(\d{2})", text[:600])
        if m:
            anchor = _date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
            claims += factcheck.extract_us_index_claims(text, anchor)
        for r in factcheck.check_claims(claims):
            c = r.claim
            items.append({"status": r.status, "file": fp.name, "kind": c.kind,
                          "claimed": c.value, "official": r.official,
                          "day": f"{c.day:%m/%d}", "sentence": c.sentence[:160], **({"note": r.note} if r.note else {})})
    green = sum(1 for i in items if i["status"] == "🟢")
    red = sum(1 for i in items if i["status"] == "🔴")
    skipped = sum(1 for i in items if i["status"] == "⚪")
    # 落檔防呆（2026-07-29 踩坑）：本 Claude 容器 proxy 擋 twse/taifex，在此跑會**全數 ⚪**；
    # 若照樣覆寫，就會把 CI 的權威結果（10 🟢）洗成「什麼都沒核對到」並隨 commit 上板。
    # 規則同專案慣例「絕不把有內容的落檔洗成空」：本次一項都沒核到、而既有落檔核到過 → 不覆寫。
    # 當天還沒有報告（items 空的）也一樣不覆寫（2026-12-23）。
    if green == 0 and red == 0 and _prev_verified():
        print(f"[數字核對] ⚪ {skipped} 項官方全數不可得（本機 proxy 擋 twse/taifex 屬正常）"
              "——保留既有落檔不覆寫（真正的核對在 CI）")
        return 0
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps({"date": d, "as_of": clock.stamp_tw(), "green": green,
                               "red": red, "skipped": skipped, "items": items},
                              ensure_ascii=False, indent=1), encoding="utf-8")
    for i in items:
        if i["status"] == "🔴":
            print(f"🔴 {i['file']}｜{i['kind']}｜報告值 {i['claimed']:,.2f} vs 官方 "
                  f"{i['official']:,.2f}（{i['day']}{'・' + i['note'] if i.get('note') else ''}）\n   ↳ {i['sentence'][:120]}")
    if red:
        print(f"[數字核對] 🔴 {red} 項與官方不符（另 {green} 🟢、{skipped} ⚪）——"
              "照常發佈但儀表板已標警示，請立即修正該數字後重推")
        return 1 if strict else 0
    print(f"[數字核對] 🟢 {green} 項與官方相符；⚪ {skipped} 項官方不可得（略過）")
    return 0


if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if a != "--strict"]
    sys.exit(run(args[0] if args else None, strict="--strict" in sys.argv))
