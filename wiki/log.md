# 知識庫日誌

> 只往後加，新的寫在最下面。格式：`## [YYYY-MM-DD] 動作 | 標題`；動作＝搬家／收錄／整理／查詢。
> 快到 1.5 萬字上限時，把最舊的整月（只剩當月時，搬最早的幾天）一字不改搬到 `docs/wiki_log/YYYY-MM.md`（只讀；裡面的「- 刪：」行 `scripts/wiki_facts.py` 照樣會讀）。2026-10 的在 `docs/wiki_log/2026-10.md`（上次「整理」也在那裡），2026-11 整個月的在 `docs/wiki_log/2026-11.md`。

## [2026-12-09] 收錄 | daily.yml 時間上限 35 分、00419A 轉正
- daily.yml `timeout-minutes` 20→35：抓取那步已要 16～18.5 分，commit 重試的 rebase＋重建會超過 20 分被取消（12/1 兩次、12/2 一次）。
- 00419A 主動施羅德AI台股（11/26 掛牌、季配、成立日 11/13）轉正進 WATCHLIST，免得 12/10 [即將登場](main/etf-upcoming.md) 的轉正守門測試變紅。

## [2026-12-09] 收錄 | 主頁頂欄兩列、市場頁放進主頁
- 使用者：「把市場頁搬出來到主畫面」「上面選單的排版…不要太亂」「選擇權那個隱藏頁還是一樣藏起來」；選了兩列、市場放最前、打開停在總經、整頁照搬點到才載入。改了 [資料更新時間區塊](main/freshness.md)、[導覽與入口](lab/nav.md)、[市場頁](lab/market-page.md)。

## [2026-12-09] 收錄 | 布蘭特、黃金換月不算漲跌
- 使用者回「好」：換月期間（到期日前 3 個交易日到到期日）比較的漲跌不算，溫度計與列印版寫「換月中」、新聞錨定不旗標。改了 [市場溫度計](main/macro-thermometer.md)、[新聞報告規則](ops/news-rules.md)。

## [2026-12-09] 收錄 | 列印版加「市場位階與雷達」
- 使用者選放在盤勢總覽前面、台股畫面向雷達、美股四個指數各一列；資料＝市場頁存的摘要 `data/lab/heat/mkt_sum.json`。改了 [列印版](main/print.md)、[市場頁](lab/market-page.md)。

## [2026-12-09] 收錄 | 盤前自動挑版本 VER 1 沒過、沒上線
- 歷史 2,042 天四項都輸現行（候選差不到 1 點、20 天雜訊更大）；看過結果試的 12 組天數與門檻也沒贏。改了 [台指選擇權](lab/txo.md)。

## [2026-12-09] 收錄 | 改頁面程式的 PR 併進 main 不會建頁
- PR #503／#505 併進 main 後網頁沒變：只動 `arm/**` 不觸發任何 workflow；併完要 dispatch `daily.yml`。改了 [部署](ops/deploy.md)；策略探勘週報加步驟 6 盤前估計檢討，改了 [策略探勘](ops/strategy-scouting.md)、[排程](ops/routines.md)。

## [2026-12-09] 收錄 | 排程會話沒有 github MCP，dispatch 被擋
- 搬家後四班沒觸發：`.claude/settings.json` 加 `gh api` dispatch 與 .ping 備援的 Bash 允許規則；改了 [MCP 審批](env/mcp-approval.md)。

## [2026-12-21] 收錄 | 盤前 08:58 再估上線（時點 C）
- 使用者回「好」、選「另開平行步驟」：`arm/lab/pm858.py`＋`scripts/pm_0858.py`；`fut_preopen.yml` 取樣那一步背景另開工作目錄跑再估、自己推 main，`fut_preopen.py` 不動；`txo_data.yml` 每晚算過去的日子（`data/lab/pm858_research.json`）；頁面今日點位多一行、註明範圍偏窄（約 75%）。改了 [台指選擇權](lab/txo.md)、[台指期早盤](lab/fut.md)、[每日時點](ops/schedule.md)；規劃第 18.1 節。

## [2026-12-21] 收錄 | 海外 ETF 持股不採用撞代號的台股中文名（00421A）
- 使用者選「海外檔不認台股名」：`etfholdings.is_overseas`／`fix_overseas`（抓取端合併時與建頁端 `view()` 都套）、`contributions` 不收台股報價；簡介改 `fund_intro.pick_intro` 分國別、缺口項帶 `country`、名稱待補列寫「代號（國別股票，名稱待補）」。改了 [ETF 持股資料](main/etf-holdings.md)、[持股簡介補齊](main/holdings-intro.md)。

## [2026-12-22] 收錄 | 08:58 再估首次實跑因 numpy 掛掉
- `fut_preopen.yml` 取樣步驟只裝 certifi，`pm858.summary` 用 numpy → 08:58 沒出數字、頁面照舊。改成純 Python 百分位（`pm858._pct`，與 numpy 預設線性內插一致）；`tests/test_pm858.py` 加「擋掉 numpy 也能算」。

## [2026-12-22] 收錄 | 00421A 日股抓東京報價、籌碼雷達不收海外持股 ETF
- 使用者回「好啊」做 00421A 後續：`etfholdings.ovs_qkey`／`overseas_quote_keys`（'8306 JP' 去 Yahoo 抓）、`contributions` 先查這個鍵；`collect.overseas_etfs`／`purge_overseas`（pos 分片拿掉 00421A、`names.json` 還原 101 筆）。改了 [ETF 持股資料](main/etf-holdings.md)、[籌碼雷達資料層](lab/chip-data.md)。

## [2026-12-22] 收錄 | 一個網站壞掉不拖垮其他美股資料；試用策略每週都有紀錄
- 盤查第 1 個 bug：那斯達克網站逾時用完整步 420 秒，加上聯準會資料的轉載站自己停住 → 每個來源各自限時、漲跌家數補漏掉的日子、殖利率用財政部補、H.4.1 用官方網頁補、停住的在頁面標出來。改了 [美股景氣頁](lab/heat-us.md)。
- 第 2 個 bug：試用紀錄只算已經結束的持有期 → `candrun.tw_live_daily`。改了 [新策略候選](lab/candidates.md)。
- 小問題：Shiller 抓錯檔、S&P 500 與那斯達克 100 名單沒跟上換股。
- 使用者：「你要懂得自評然後再回報」「自己不斷自我修正到準確」→ [使用者偏好](user.md)。新來源先用 `.ping/lab` 在分支上對真的網站試跑、逐期核對再接。
- 被擋的來源：失業救濟金加 FRED 正式介面、外資淨匯入加人工檔 `config/sfb_flow.json`。改了 [台股景氣溫度頁](lab/heat-tw.md)。
- 獨立審查抓到 6 個錯：試用紀錄不含股利、只有一邊報價也記、名稱還原漏掉中文名、失業救濟金收到初步數字、兩處來源壞掉會卡住後面。改了 [新策略候選](lab/candidates.md)、[回測方法 v3](lab/backtest-v3.md)、[泡沫](lab/bubble.md)。
- 資料停住的盯梢（`datawatch`）、「今年美股」表恢復、跨年停在年底。改了 [籌碼雷達介面](lab/chip-ui.md)、[研究紀錄](lab/cfg-research.md)、[每日 SOP](ops/daily-update.md)。
- 自評第三輪：11 月營收晚兩天讓 12/11 的新飆股名單少了 50 檔（備援、到齊才記、重記）、含息價把配股還原兩次與減資當成漲、盯梢漏掉三項、「今年美股」表過年後範圍與名次還會動。改了 [新飆股前瞻記錄](lab/boom-live.md)、[資料層](lab/chip-data.md)、[跨主題的教訓](lessons.md)。
- 2027-02-01（春節前最後交易日）被當成休市：名單、換股日會差一天。改了 [行事曆與資料可信度](main/calendar.md)。
- 自評第四輪：減資改用官方參考價換算、季報到齊看每一欄、期限遇到週末的補抓、等資料時選股頁不叫人買過了的日子、過年後不誤報策略熔斷停住；第五輪補量的上限、KY 營收頁、減資後的買進價寫法。改了 [回測方法 v3](lab/backtest-v3.md)、[新飆股前瞻記錄](lab/boom-live.md)、[資料層](lab/chip-data.md)。
- 自評第六輪：配股沒換算（94 檔的官方價與 Yahoo 價股數單位不同，緯穎 8/3 被看成開高 206%）→ 量「Yahoo ÷ 官方」換算、現金增資不換算，`Data.series` 與 `Px` 同一套；「今年每一筆」過年後停在年底、「上線以來」與上線後那一欄換算減資。改了 [回測方法 v3](lab/backtest-v3.md)、[研究紀錄](lab/cfg-research.md)、[跨主題的教訓](lessons.md)。

## [2026-12-23] 收錄 | 配股改用官方明細；ETF 帳本不再把配股當成加碼
- 自評第七輪：獨立審查抓到成本線與收盤單位不同、配股倍數三檔不對 → 每天抓證交所除權息明細（`stkdiv.json`），法人買賣超、成本線、帳本都換成同一個單位；順著查到帳本把一兩檔 ETF 持有的配股記成加碼。
  改了 [資料層](lab/chip-data.md)、[回測方法 v3](lab/backtest-v3.md)、[跨主題的教訓](lessons.md)；主頁的 ETF 持股異動也有同樣問題，記在債務帳。

## [2026-12-23] 收錄 | 八檔 ETF 的揭露日改回真正那天；共識加碼的回測成績下修
- 自評第八輪：獨立審查查出「晚一天入帳」其實是 `pos` 分片 291 份日期標晚一天，自己用另一種算法驗過才改；上市配股後一個月內的發行股數、還沒入帳那天的成交價單位也一起修。
  共識加碼・開低進場 2026-07～10 的回測：43 筆平均 +2.0%、贏大盤 1.8 個百分點 → 50 筆 +1.2%、1.0 個百分點（95% 範圍 −0.6～+2.7，含 0），頁面上的評級 B → C（成本加倍、去掉最好的 5% 之後都沒贏同一批股票）；現在的清單、買賣與 10/9 以後的紀錄沒有變。
  改了 [資料層](lab/chip-data.md)、[跨主題的教訓](lessons.md)、`docs/code_debt.md`。
