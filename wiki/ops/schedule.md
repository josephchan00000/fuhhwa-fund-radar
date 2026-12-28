# 每日時點地圖與 cron

> 每天台北時間哪一班做什麼：Routine 負責準時、GitHub cron 只當兜底（2026-08 遲到 1~3 小時，2026-12 變成 4~9 小時）、盤後刷新與當日完整性看門狗、07:15 備援。
> 原始資料：CLAUDE.md「每日固定時間自動更新」段的盤後刷新、cron 遲到、時點地圖、備援四條；程式：`.github/workflows/afterhours_refresh.yml`、`scripts/check_afterhours_fresh.py`。
> 最後更新：2026-12-25
> 正本就是這一頁（2026-10-29 CLAUDE.md 瘦身時搬來；瘦身前全文 `git show d6ed51029:CLAUDE.md`）。

## 現在怎麼運作

### 時點地圖（台北時間；2026-08-03 起，2026-08-07 補入 05:08）

- 03:23 cron：`eq_docs.yml` 刪掉前一天以前的個股報告文件包臨時分支（`claude/eqdocs-tmp/`；只清不抓，見 [個股報告](../lab/equity-report.md)）。
- 05:08 Routine：費半 ^SOX／台積電 ADR 昨夜收盤入檔（美東收盤後，供 06:35 晨報引用）。06:15 etf_holdings cron：被動式隔夜 PCF。
- 06:35 Routine：新聞（push 觸發 daily.yml 全量；07:15 cron 兜底）。cron 兜底沒指定分支，會抓下全部 claude 分支、挑最新有今天台股報告的那條（2026-11-01 有 86 個、約 25 秒；見債務帳 `docs/code_debt.md`）。
- 08:46 前後 用台指期 08:45 開盤重估 09:01、更新選擇權頁（同一個 `fut_preopen.yml`，取樣之前那兩步；08:57 之後不開始；docs/lab_premarket_plan.md 第 16 節）。2026-11-13 起平日 07:52 由 Routine ⑧ dispatch 這支 workflow，凌晨那幾班 cron 只兜底（11/13 最早開跑的那班 08:43 才來，差點趕不上 08:45）。
- 08:58～09:00:15 台指期盤前取樣（`fut_preopen.yml` 凌晨 03:47～07:17 五班 cron，最早的那班等到 08:58；docs/lab_fut_plan.md 第 10 節）；同一步背景 08:58:00 用台指期即時價再估 09:01、自己推 main，約 08:58 半進 main（2026-12-21 起；docs/lab_premarket_plan.md 第 18.1 節）。
- 15:33 Routine → 15:40·當日三大法人、外資期貨、ETF 當日漲跌、全球溫度計上線；**＋前十大簡介缺口順手補**（主責見 [全部更新](daily-update.md) 9⑤，2026-08-12 使用者指定掛本班）。
- 20:47 Routine → [個股報告](../lab/equity-report.md)（網頁申請的＋接下來 2 個交易日要買的，每班最多 3 家；沒事就安靜結束；push 經 daily.yml 併檔、建頁）。
- 21:47 Routine ⑨ → dispatch `afterhours_refresh.yml`＋`etf_holdings.yml`，~22:05 融資融券、P/C 比、基金 NAV、主動式 ETF 當日 PCF 一起上線（2026-12-25 起併入原本 18:58 那班，淨值與持股晚約 3 小時；融資 2026-11-20 起走這班）；約 22:37 自驗一次，缺了才補觸發、推播。
- 22:05 cron 兜底（盤後刷新只剩這一班，實際多在 02:40～06:00 到）；17:40 cron 兜底 ETF 持股。
- 週頻：週一 08:05 Routine → [ETF 募集週掃](etf-weekly-scan.md)（更新 `data/etf_upcoming.json`，push 經 daily.yml 併檔上線）；週日 19:00 strategy_cands.yml 排程（試用中的候選補紀錄、補算）、
  每月第一個週一 09:47（2026-12-25 前每週）→ [策略探勘](strategy-scouting.md)（新候選經 strategy_cands.yml 合併通道回測、併進 main、重建）。Routine 見 [排程搬家](routines.md)。
- 週末（2026-11-27 使用者：「週六週日暫停、週一早上再執行」）：Routine 週六週日都不跑——沒有週末新聞（儀表板沿用週五的，週一 06:35 照週末累進時窗整理），週五晚的美股收盤由週六 07:15 daily.yml cron 抓進來；資料仍靠 GitHub cron（週六 07:15 daily、etf_holdings 每天兩班、週六 verify）。
- 週六 13:17 cron：`verify.yml` 先更新官方公布日表（`scripts/fetch_reldates.py`），再計算核對（`scripts/run_verify.py`，只讀資料、commit `data/lab/verify_status.json` 與 `data/lab/heat/reldates.json.gz`；不一致時頁面標紅、推播一行、不擋發佈；見 [籌碼雷達介面](../lab/chip-ui.md)「後台自我驗證」）。

### 三層（2026-08-03）

1. **準時＝Routine**（05:08、07:52、15:33、21:47）：火進主會話打 workflow_dispatch，秒級開跑。
2. **cron 只當自癒兜底**（22:05 一班；2026-12-25 前是 15:40／19:10／22:05 三班）；重複場次由 `check_afterhours_fresh.py --guard` **零請求早退**，多班次不放大對 TWSE/etfinfo 的請求。
3. **當日完整性看門狗**（同腳本 `--write`/`--assert`，根治「run 全綠、無 commit、沒人知道」）：交易日 16:30 後三大法人須含今日、22:45 後融資融券須含今日且 NAV 不斷更；
   缺 → `data/afterhours_alert.json` 入板（「網頁更新時間」列紅章＋瀏覽器 16:40／22:50 兩個時窗的延遲橫幅）＋ workflow 最後一步 exit 1（run ❌ → failure 信）
   ＋ Routine 自驗 50~60 分後「失敗才推播」（使用者 2026-08-03 選）。交易日看**證交所官方休市表** `arm/twholidays`（2026-10-13 起，之前讀行事曆市況段，
   見 [行事曆](../main/calendar.md)「資料可信度盤查」）；官方表未涵蓋時退回市況段，**市況寫了日期就只認今天那一天**。

### 準時鐘（2026-12-25 使用者回「好喔」，試跑 12/28～12/30 三個交易日）

使用者 2026-12-25：「GitHub 自己的排程不花你的額度 這怎麼解決」「因為會延遲很久」。`.github/workflows/clock.yml`＋`scripts/ontime.py`：每 30 分鐘接力一棒，時間到就用指令觸發該跑的 workflow，再叫下一棒。
等待用 GitHub 環境 `clock` 的等待計時器（Settings → Environments，30 分；容器的 proxy 擋這個 API，要使用者自己設一次），官方文件：公開 repo 可用、等待不計費。
計時器沒設好時這一棒會停下來（不然會無限連跑）；接力斷了由它自己的 cron 重新開始。
試跑時和 Routine 並行：Routine 來的時候先看準時鐘幾分鐘前有沒有觸發同一支（`actions/workflows/{檔}/runs?event=workflow_dispatch`），有就不重複、沒有才自己觸發並記下來；三個交易日都準時才停掉 05:08、07:52、21:47 三個 Routine；15:33 的補簡介改由 06:35 那班推完新聞後做。
試跑紀錄（開出的時間）：12/25 休市日先試 15:33:01、21:47:02；12/28 07:52:01、15:33:01、21:47:01、21:47:02（全部準時；同一天的 Routine 21:47 那班 21:50 才到）。
（同組只留一個排隊的：後來的 GitHub 排程會把準時鐘那輪擠成 cancelled，但一定還有一輪在做，不是漏做。）

`afterhours_refresh.yml`（2026-07-31 建）：抓取（失敗沿用既有落檔）→ 看門狗寫警示 → check_numbers → 重建 → commit → Deploy Hook → 完整性斷言；
**data/ 無任何變更（休市日）就早退**、不空 commit、不碰 `reports/**`。

**備援**：repo cron **台北週一~六 07:15**（2026-07-20 起，原 06:50）＝「事後兜底」：Routine 失敗時新聞沿用前日（或撿分支已推的今日新聞），NAV／持股／ETF 照樣更新；
頁面瀏覽器端「逾 2 天未重建」紅色橫幅當最後防線。

## 不能改的規則

- **勿再把準時性寄託在 cron 上**；多班次仍是對齊公布時點的事件驅動、**不是高頻輪詢**（07-31 與使用者確認過不做 30 分鐘輪詢）。

## 踩過的坑

- **GitHub cron 越來越晚（2026-12-25 量近三週）**：每一班都有來，但盤後 15:40 那班 22:18～隔天 01:07 才到、22:05 那班 02:40～06:00、ETF 17:40 那班半夜、週六 10:05 的美股週更 15:36～隔天 00:41；
  盤前那五班 18 天有 11 天趕不上 08:45。同一時間用指令觸發（dispatch）中位數 6 秒、最慢 22 秒就開跑——慢的只有「定時」這個功能。盤後三班最近 15 次只有 2 次推進市場溫度計，減成一班。
- **慢的那一班會把舊資料蓋回來（2026-12-24）**：兩班同時跑，後推的那班 `git pull --rebase -X theirs` 會拿自己比較舊的檔蓋掉 main 上比較新的（12/23 HYG、IEF、強勢品質股檢查從 12/22 退回 12/21）→ 三支 workflow 在 rebase 之後都跑 `scripts/keep_newer.py`：`data/` 裡最後資料日比較新的那一版留著；一天一個檔的分片（`mkt`、`pos`）改看內容，main 有、本班沒有的那幾塊併進來（12/23 櫃買行情曾這樣不見三小時）。
- **推不進 main 就丟掉抓好的資料（2026-12-24 18:58）**：00991A 當天的持股抓到了，三次都被別的流程搶先（盤後刷新、合併程式觸發的重建）——重試每次先重建網頁 4 分鐘才推，第三次重建完沒再推就放棄。
  現在 `daily`、`afterhours_refresh`、`etf_holdings` 最後都叫 `scripts/push_data_only.sh`：先推重建好的那一版，不行就只推資料（網頁用 main 那一份，幾秒推完）、另外派 `daily.yml` 只重建網頁。
- **時間上限要加總看（2026-12-23）**：每一步都有自己的 `timeout`，盤後刷新加起來 62 分鐘、整支卻只給 30 分鐘；幾個來源同時變慢時整支先被砍，抓到的全部沒 commit。→ 盤後 90、每日 80、持股 45 分鐘，`tests/test_workflow_limits.py` 會加總檢查；推送重試一律 `git pull --rebase --autostash`（同一支測試）。
- **GitHub cron 是 best-effort，「系統性遲到 1~3 小時、偶爾整班消失」（2026-08-03 定調）**：etf_holdings 17:40 班連五個交易日遲 1.5~3 小時；afterhours 兩班自 07-31 建立**從沒準時開過工**
  （首次 schedule 觸發＝08-03 18:56，當晚 22:05 班整班消失），與「三大法人從不抓當日」的程式 bug 疊加成 08-03 的靜默失敗 → 三層。
- **把預告別天的休市當成今天（2026-09-24）**：市況段「台股 9/25 因中秋節休市」曾把當日判成非交易日 → 只認寫明的那一天。
