"""抓很多個來源的腳本（fetch_heat、fetch_heat_us）：一個網站壞掉不能拖垮其他的——每個來源有自己的時間上限。"""
from __future__ import annotations

import signal
import time


class TooLong(BaseException):
    """一個來源等太久。用 BaseException：抓取程式裡的 except Exception 不會把它吃掉、繼續等下一個請求。"""


def _alarm(*_):
    raise TooLong


def run(tag: str, name: str, fn, *a, limit: float | None = None, **kw) -> bool:
    """跑一個來源，失敗、逾時都只少這一個；limit＝最多等幾秒（None＝不限，回補用）。"""
    log = lambda m: print(f"[{tag}] {name}{m}", flush=True)   # noqa: E731
    t0 = time.time()
    old = signal.signal(signal.SIGALRM, _alarm) if limit else None
    try:
        if limit:
            signal.setitimer(signal.ITIMER_REAL, limit, 10)    # 之後每 10 秒再叫一次：第一次可能剛好在等平行請求收尾
        n = fn(*a, **kw)
        log(f": {n} 筆新增或改動（{time.time() - t0:.0f}s）")
        return True
    except TooLong:
        log(f" ✗ 超過 {limit:.0f} 秒，放棄這一個、其他照抓")
        return False
    except Exception as e:                                    # noqa: BLE001 —— 每個來源各自失敗
        log(f" ✗ {type(e).__name__}: {str(e)[:200]}（{time.time() - t0:.0f}s）")
        return False
    finally:
        if limit:
            signal.setitimer(signal.ITIMER_REAL, 0)
            signal.signal(signal.SIGALRM, old)
