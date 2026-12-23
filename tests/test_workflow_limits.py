"""CI 流程的時間上限與推送重試（2026-12-23 盤查踩過的坑）。"""
import re
from pathlib import Path

WF = Path(__file__).resolve().parents[1] / ".github" / "workflows"
FUND = Path(__file__).resolve().parents[1] / "scripts" / "daily_fund.sh"


def _limits(txt: str) -> tuple[int, int]:
    """→ (依序跑的 timeout 加總, 平行那幾支最久的)。平行＝寫在 `( timeout …` 裡丟到背景的。"""
    seq = par = 0
    for ln in txt.splitlines():
        if ln.lstrip().startswith("#"):
            continue
        m = re.search(r"(\(\s*)?timeout (?:-k \d+ )?(\d+) ", ln)
        if m:
            seq, par = (seq, max(par, int(m[2]))) if m[1] else (seq + int(m[2]), par)
    return seq, par


def test_job_limit_covers_every_step_limit():
    """每一步都有自己的上限，加起來卻比整支的上限長：幾個來源同時變慢時整支先被砍，抓到的全部沒 commit。"""
    fund = sum(_limits(FUND.read_text(encoding="utf-8")))
    for f in ("afterhours_refresh.yml", "daily.yml", "etf_holdings.yml"):
        s = (WF / f).read_text(encoding="utf-8")
        s = re.sub(r"\n      - name: 探針.*?(?=\n      - name:)", "", s, flags=re.S)         # 只在探針模式跑的不算
        job = int(re.search(r"timeout-minutes: (\d+)", s)[1])
        need = (sum(_limits(s)) + (fund if f == "daily.yml" else 0)) / 60
        assert need > 5 and need + 15 <= job, f"{f}：各步加起來 {need:.0f} 分鐘＋重建與推送 15 分鐘，整支上限只有 {job}"


def test_every_push_retry_can_rebase_with_a_dirty_tree():
    """沒有 --autostash 時，工作目錄有沒 commit 的檔就回「You have unstaged changes」，重試幾次都一樣，抓到的資料整批不見（2026-11-20）。"""
    bad = [f"{f.name}:{i}" for f in WF.glob("*.yml") for i, ln in enumerate(f.read_text(encoding="utf-8").splitlines(), 1)
           if re.search(r"git pull .*--rebase", ln) and "--autostash" not in ln and not ln.lstrip().startswith("#")]
    assert bad == []


def test_unknown_backfill_mode_fails():
    s = (WF / "lab_backfill.yml").read_text(encoding="utf-8")
    assert 'elif [ "$MODE" = "full" ]' in s and "沒有這個模式" in s


def test_code_merge_rebuilds_pages():
    """程式併進 main 要自動建頁（2026-12-09 使用者：「我看網頁排版還沒更新」）；已有一輪在排隊就不重複。"""
    s = (WF / "rebuild_on_merge.yml").read_text(encoding="utf-8")
    assert "branches: [main]" in s and "'arm/**'" in s and "daily.yml" in s and "status=$s" in s and "actions: write" in s
