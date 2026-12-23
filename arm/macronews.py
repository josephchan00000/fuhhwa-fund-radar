"""昨夜美股交易時段・總經／政策面速寫（復華基金追蹤版本）—— 版型規格 ＋ 產出讀取。

第三種新聞（與 usnews 公司/產業面、twnews 台股並列），聚焦「政策面」：
  ① 川普主導的美國政府政策（白宮／行政命令／關稅／對中／外交）
  ② 聯準會重大訊息（主席／副主席／FOMC／利率）
  ③ 重大國際政策（戰爭、制裁、能源／出口管制／科技封鎖）

同 prompt-pack 哲學（純 Python 不杜撰新聞）：
  · scripts/gen_macronews.py 產提示包 reports/macronews/prompts/{date}.md；
  · 會上網查證的 Claude（訂閱額度）產 reports/macronews/{date}.md；
  · dashboard 讀「最新一份」呈現「總經・政策」區塊，跑合規掃描標燈。

解析／萃取／禁用詞掃描沿用 arm/usnews（extract_cards 已支援事件屬性＋重要度徽章）。
"""
from __future__ import annotations

import json
import re
from datetime import date, timedelta
from pathlib import Path

from . import usnews

ROOT = Path(__file__).resolve().parent.parent
NEWS_DIR = ROOT / "reports" / "macronews"
CAL_DIR = ROOT / "reports" / "macrocal"        # 本週經濟數據行事曆

# 政策面版型（多找＋事件屬性＋重要度，與 usnews/twnews 同一套徽章標準）
SPEC_MACRO = f"""【版型：昨夜美股交易時段・總經／政策面速寫包】
角色：台灣投信給內外部溝通使用的「政策面速寫編輯」。針對【昨夜美股交易時段】，用 WebSearch 實際查證。

範圍（只收下列三類，其餘不收）：
  ① 川普主導的美國政府政策（白宮／行政命令／關稅／對中／外交）
  ② 聯準會重大訊息（主席沃許（Kevin Warsh）／副主席／FOMC 會議與聲明／利率路徑）
  ③ 重大國際政策（戰爭、制裁、能源／出口管制／科技封鎖）
{usnews.SRC_RULE_GLOBAL}
（政策面以 Reuters／Bloomberg／WSJ／FT 的 Top News／Most Read／Market Wrap 為主要掃描面；）
可各補 ≤1 段 JPMorgan／Goldman Sachs／Morgan Stanley／BlackRock 政策評論（附日期）。
每則附來源連結與台北時間戳（TST；例：2026/07/02 09:30 TST，並於卡末再標一次）。

【數量與門檻】**至少 4 則、上不封頂**，收錄所有「重要度 6 分以上」的政策事件；
以「24 小時內」為主、跨站比對首發與更新。排序：先依重要度高→低，同分再新→舊。

{usnews.ETYPE_RULE}
{usnews.SEV_RUBRIC}
{usnews.HILITE_RULE}
{usnews.BRIEF_STYLE}
{usnews.READ_RULE}
{usnews.LABEL_RULE}
{usnews.depth_note(200)}
{usnews.move_note('macro')}
{usnews.pick_note('macro')}
（政策面重要度參考（投資影響本位）：9–10＝改寫全市場定價的政策事件——央行政策路徑轉向（升降息／縮表／非常規操作）、
 重大稅率・關稅正式落地、系統性金融事件，或已牽動美債殖利率／美元指數／油金／S&P500·Nasdaq 大盤級波動
 且具結構性（影響 >3 個月或跨產業）；
 7–8＝使單一主要資產或產業「實際」明顯波動（隔夜 ±1% 級或官方序列旗標級），或已排定生效時點、影響範圍明確的政策行動；
 6＝方向性政策／風險訊號，傳導路徑具體但衝擊未實現；
 地緣戰事依共用評分校準以「資產通道」計分——例行戰況若無對應資產反應、未新增投資暴險＝≤5 不成卡、總覽帶一句即可；
 央行／利率／匯率／財政／關稅類走折現率通道牽動所有資產，同等證據下天然高於單一地緣事件。）

版面：
  ## 🔹前後 24 小時政策總覽
     ↑ 段名行原樣照抄（含 ##）；內容：（Fed／美政府／國際政策各 1 句 ＋ 1 句市場解析：資產大漲大跌時點出主因）
  🔹政策新聞卡（每則 200–320 字，依「分析深度」要求寫滿因果鏈；≥4 則）：
     標題（來源＋日期＋TST｜【新事件】或【延伸】｜重要度 N/10）  ← 括注三段缺一不可，供儀表板解析徽章
     1. 新聞摘要（2–3 句） 2. 一句話重點 3. 漲跌分析 4. 對全球經濟影響
     5. 對資產影響（美債殖利率／美元／WTI·Brent／金價／股指／加密，依內容取捨）
     6. 對產業受益／受害 7. 對市場情緒影響
     8. 參考連結（逐條列來源與機構評論日期；**每卡至少 1 條 [來源標題](URL) markdown 可點連結**）
  🔹次級觀察摘要（Top 政策不足 4 則時補充）
  I. 合規揭露（附完整揭露段）
用語合規：僅市場資訊彙編/教育用途、非投資建議；禁用詞見 usnews.BANNED；機構觀點以
『該機構表示／認為／估測（日期）』呈現；不預測報酬、不以過去績效推未來。
查不到或跨來源矛盾者只留方向、標「以官方為準」，切勿杜撰數字。
（若文中提及基金主題，附揭露：投資人申購本基金係持有基金受益憑證，非本文提及之投資資產或標的。）"""


# 本週財經行事曆版型（給提示包用）——2026-07-05 使用者需求：
# 除美國經濟數據外，加入歐盟、中國、日本重點數據與「重要企業財報／法說」。
SPEC_CAL = """【版型：本週重點財經行事曆（全球數據＋台灣區＋海外財報）】
用 WebSearch 查證本週（週一~週五，以台北日期所在整週）重點財經行事曆。
「項目」欄一律加前綴（休市列可免），共七類、分三區呈現：
  ▸ 全球數據：美：／歐：／中：／日：
  ▸ 台灣區（網頁合成一張表）：台：（官方經濟數據）／台股：（公司法說・財報）
  ▸ 海外財報：財報：
  · 美：非農/失業率/時薪、CPI/PCE/核心通膨、FOMC 與 Fed 官員排定談話、GDP、零售銷售、
    ISM/PMI、初領失業金、JOLTS、消費者信心、重大財政/關稅時程；並標示美股休市日。
  · 歐：ECB 利率決議與官員談話、歐元區 CPI/PMI/GDP/零售銷售、歐盟重大貿易／關稅／監管時程。
  · 中：CPI/PPI、進出口、官方與財新 PMI、社融/信貸、LPR 與人行動作、重大政策會議。
  · 日：日銀（BOJ）會議與官員談話、CPI、短觀、薪資／貿易數據。
  · 台：台灣官方經濟數據**只收六類**——央行理監事會利率決議（季會）、財政部出口、經濟部外銷訂單、
    主計總處 CPI、主計總處 GDP 概估／經濟成長率預測、國發會景氣對策信號；**至多 4 列**。
    日期以主計總處「國家統計發布時間表」或主管機關公告為準；「前值」填上月（季）官方值。
    本週六類皆無公布時，「註」必寫「台：本週無台灣重點經濟數據」（內容 QA 據此確認有查）。
  · 台股：本週台股公司事件——法說會（含線上）、董事會通過季報／年報、台積電月營收、
    權值龍頭除權息。**選股以提示包下方【台股公司觀察清單】為準**（復華持股＋權值龍頭，
    排越前面越優先），逐家查本週有無事件；清單外只收當週媒體大幅報導的市場焦點級法說。
    項目寫「台股：公司名（代號）Q3法說會」——**代號必填**（儀表板據以掛「復華持股」章；
    多家同日可併一列「台股：聯發科（2454）、日月光投控（3711）法說會」）。
    「預期」＝具名來源的市場共識（營收／EPS，加 *）、「前值」＝上季實際或公司本季財測區間；
    已舉行者「實際」填一句要點（≤20 字，如「Q4 營收財測季增 5–8%」）。
    日期以公開資訊觀測站「法人說明會一覽表」或公司公告為準，媒體「法說會行事曆」須兩來源一致。
    **至多 8 列**（持股多者優先），其餘在「註」一句帶過；清單內本週無事件時，「註」必寫
    「台股：本週無觀察清單內公司法說／財報」。
  · 財報：本週排定之**海外**重要企業財報／法說會（美股大型權值與關鍵半導體、歐日韓指標企業；
    「預期／前值」欄可填市場共識 EPS 或營收，查不到填「—」）。台股公司一律用「台股：」。
以「已公布」列出實際值、「未公布」留待公布。

【精簡規則——讀者要的是「這週哪幾個時點要看」，不是把所有能查到的都列上（2026-10-13 使用者：
「不要讓資訊過於複雜零散」）】
  ① **總列數 ≤ 30**（休市列不計）。超過就依「對市場影響」刪尾端，不是縮字。
  ② **同一指標的不同口徑併一列**：月增／年增／核心寫成一列，主口徑在前、次口徑括號——
     如「美：9月CPI（年增；核心）」預期「+3.6%（核心+3.0%）*」。不同指標（CPI 與 PPI）仍分列。
  ③ **只收「事先排定」的事件**：數據公布、央行會議、排定的官員談話／聽證、峰會與重大會議、
     財報法說、休市。突發新聞與已發生的事件回應（如「某國回應某提議」）屬總經報，不入行事曆。
  ⑤ **央行首長排定談話必列**（2026-10-16 使用者抓包：Fed 主席沃許 10/16 台北 11:30 曼谷 IMF 年會對談，
     同日總經報已寫「今日 11:30 沃許曼谷談話」，行事曆卻整週沒列）：每次產出都要專門搜一次
     「本週 Fed 主席／副主席、ECB 總裁、日銀總裁、人行行長的排定公開談話、演說、對談、國會證詞」
     （FOMC 會前緘默期之前的最後一場尤其要列），查到就列，項目寫「美：Fed主席沃許談話（場合，台北HH:MM）」。
     底稿（昨日版）沒有不代表沒有——這類談話常在週中才公布行程。
  ④ **引言只寫三段**：「更新：…；市況：…；本週焦點：…（≤80 字，本週最關鍵 1–2 個時點；
     段內用「、」「，」分隔、**勿用「；」**——網頁以「；」切成條列，用了會被拆成兩條）」，
     整行 ≤220 字。昨夜重點不寫——同頁「政策總覽」已有，重複只會讓讀者讀兩遍。
     詳細的資料來源、口徑說明一律放表下「註」（網頁與列印版不顯示，供查核）。

嚴格輸出成一個 markdown 表格（欄位固定、供程式解析）：

# 本週重點財經行事曆（{起}–{迄}）
> 更新：{今天}；市況：台股 正常交易｜美股 正常交易｜日股 7/20 海之日休市｜韓股 正常交易｜陸股 正常交易｜港股 正常交易；本週焦點：{≤80 字}

「市況」段格式固定（供儀表板「今日重點」雙視圖解析，**勿改格式**）：六市場依序
台股／美股／日股／韓股／陸股／港股，以全形「｜」分隔；各市場填「正常交易」或
「M/D 因〇〇休市」（同週多日以「、」連列；查證各交易所本週公告假期，勿杜撰）。
**台股與美股兩欄一律照提示包【交易日曆錨定】的官方休市表寫**（證交所／NYSE 公告；2026-10-13 起，
市況台股欄與官方表不一致 → 內容 QA 🔴）——這段文字曾直接驅動盤後看門狗的交易日判定。

| 日期 | 項目 | 預期 | 實際 | 前值 | 狀態 |
|---|---|---|---|---|---|
| 07/02 | 美：6月非農就業 | +11.5萬 | +5.7萬 | +14.4萬 | 已公布 |
| 07/01 | 美：Fed理事沃勒談話 | — | 支持近期降息、關稅通膨屬一次性 | — | 已公布 |
| 07/03 | 美股國慶假期休市 | — | — | — | 休市 |
| 07/02 | 歐：歐元區6月CPI（年增；核心） | +2.0%（核心+2.3%） | — | +1.9%（核心+2.3%） | 未公布 |
| 07/03 | 中：6月財新服務業PMI | — | — | 51.1 | 未公布 |
| 07/01 | 日：日銀短觀（Q2 大型製造業） | +12 | +13 | +12 | 已公布 |
| 07/08 | 台：6月出口（年增） | — | — | +38.6% | 未公布 |
| 07/16 | 台股：台積電（2330）Q2法說會 | — | — | 財測營收284–292億美元 | 未公布 |
| 07/02 | 財報：美光（MU）FY26Q3 財報 | EPS 2.5美元 | — | — | 未公布 |

規則：日期用 MM/DD；狀態只填「已公布／未公布／休市」三者之一；已公布須填實際值，未公布實際值填「—」；
數字查不到或跨來源矛盾者填「—」並不杜撰。**未公布之數據列（如初領失業金、CPI/PPI、零售銷售、
消費信貸等），盡量以可靠第三方（Trading Economics／Investing.com／FXStreet／investingLive 等）
之市場共識填「預期」欄，並在數值後加「*」**（＝市場共識預估、非官方，儀表板會轉成橘色上標＋頁尾註解，
來源寫進本表下方「註」）；查無一致共識才填「—」。會議／談話／公聽會等無預期值項目「預期／前值」
維持「—」；**談話／會議類一旦標「已公布」，「實際」欄改填一句話要點**（≤20 字的立場或結論，
如「通膨風險大於就業、必要時支持升息」，以主流媒體報導查證）——**不得「已公布」卻留「—」**
（2026-08-06 使用者回報：庫克談話已公布、實際欄卻仍是「—」，等於白列一行）。
至少涵蓋本週所有交易日的重點項目（無數據日可只標休市或略過）；
歐／中／日與海外財報僅收「對市場有影響力」的重點項目，勿灌水湊列。
僅為資訊彙編、非投資建議；不預測數值、不含禁用詞。"""


# 行事曆「項目」欄的地區／類別前綴（美：／歐：／中：／日：／台：／台股：／財報：）——
# md 檔保留前綴供程式解析；儀表板顯示時轉成彩色小徽章。網頁分三區：全球數據（美歐中日）／
# 台灣區（台：官方數據＋台股：公司法說財報合一張表）／海外財報。「台股」須排在「台」之前。
_REGION_RE = re.compile(r"^(美|歐|中|日|財報|台股|台)\s*[：:]\s*")
TW_REGIONS = ("台", "台股")       # 台灣區＝這兩類合成一張表（2026-10-13：台灣資訊集中一處、不零散）


# ── 行事曆「台股公司」觀察清單（2026-10-13 使用者：「行事曆是不是也要把台股的重要公司法說
#    或是財報公布都加進去」）。舊版型只寫「台股台積電等指標企業」，歷史行事曆裡的台股公司
#    事件因此只出現過台積電。清單由資料推出、不寫死名單：復華基金前十大＋本家 ETF 前十大
#    （＝讀者真正持有、法說最牽動淨值者）＋0050 前十大（權值龍頭，依每日 PCF 權重）。
#    提示包據此列「本週必查」，儀表板據此替行事曆列掛「復華持股」章——同一份清單，兩邊不會漂。
_TW_CODE = re.compile(r"^[1-9]\d{3}$")       # 台股公司代號（00 開頭是 ETF——組合型基金持有的 0050 不算公司）
_TW_ITEM_CODE = re.compile(r"[（(](\d{4})[）)]")
_TW_COUNTRY = ("台灣", "臺灣")
TW_CAP_ETF = "0050"           # 權值龍頭的來源 ETF
TW_CAL_MAX = 8                # 行事曆台股列上限（法說旺季清單內公司可能一週十幾家，持股多者優先）
TW_DATA_MAX = 4               # 台灣官方經濟數據列上限（只收六類核心數據）
CAL_MAX_ROWS = 30             # 行事曆總列數上限（休市列不計）——2026-10-13 使用者：「不要讓資訊過於複雜零散」
CAL_NOTE_MAX = 220            # 引言（> 行）字數上限：只留 更新／市況／本週焦點


def _read_json(p: Path):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return None


def tw_watch(funds: list[dict] | None = None, eh_doc: dict | None = None,
             profiles: dict | None = None) -> list[dict]:
    """台股公司觀察清單 [{code, name, funds, etfs, cap}]（讀檔失敗一律 fail-open，回讀得到的部分）。
      funds＝出現在幾檔復華基金前十大；etfs＝持有它（前十大）的本家 ETF 代碼；cap＝0050 前十大。
    排序：復華持股（基金檔數＋本家 ETF 檔數）多者在前，同數依權值；純權值龍頭殿後。"""
    if funds is None:
        funds = [d for f in sorted((ROOT / "data" / "funds").glob("*.json"))
                 if not f.name.startswith("_") and isinstance(d := _read_json(f), dict)]
    if eh_doc is None:
        eh_doc = _read_json(ROOT / "data" / "etf_holdings.json") or {}
    if profiles is None:
        profiles = (_read_json(ROOT / "config" / "holding_profiles.json") or {}).get("profiles") or {}
    out: dict[str, dict] = {}
    names: dict[str, list[str]] = {}       # 代號 → 各來源名稱；取最短者＝常用簡稱（台積電，非「台灣積體」）
    for pname, p in profiles.items():
        tk = str((p or {}).get("ticker") or "")
        if _TW_CODE.match(tk) and (p or {}).get("country") in _TW_COUNTRY:
            names.setdefault(tk, []).append(pname.rstrip("*").strip())

    def row(code: str, name: str) -> dict:
        if name:
            names.setdefault(code, []).append(name)
        return out.setdefault(code, {"code": code, "name": "", "funds": 0, "etfs": [], "cap": False, "w": 0.0})

    for f in funds:
        for h in f.get("top_holdings") or []:
            tk = str((profiles.get(h.get("name")) or {}).get("ticker") or "")
            if _TW_CODE.match(tk) and (profiles.get(h.get("name")) or {}).get("country") in _TW_COUNTRY:
                row(tk, str(h.get("name") or "").rstrip("*"))["funds"] += 1
    etfs = (eh_doc or {}).get("etfs") or {}
    try:
        from . import etfwatch                             # 函式內匯入：本模組被 etfwatch 以外多處引用
        own = [c for c, n, *_ in etfwatch.watch_tuples() if "復華" in n]
    except Exception:
        own = []
    for code in own + [TW_CAP_ETF]:
        hs = sorted(((etfs.get(code) or {}).get("holdings") or []),
                    key=lambda h: -(h.get("weight") or 0))
        top = [h for h in hs if _TW_CODE.match(str(h.get("stock_id") or ""))][:10]
        for h in top:
            r = row(str(h["stock_id"]), str(h.get("name") or ""))
            r["w"] = max(r["w"], float(h.get("weight") or 0))
            if code == TW_CAP_ETF:
                r["cap"] = True
            elif code not in r["etfs"]:
                r["etfs"].append(code)
    for c, r in out.items():
        r["name"] = min(names.get(c) or [c], key=len)
    rows = sorted(out.values(), key=lambda r: (-(r["funds"] + len(r["etfs"])), -r["w"], r["code"]))
    for r in rows:
        r.pop("w", None)
    return rows


def tw_held(watch: list[dict]) -> dict[str, dict]:
    """觀察清單中「復華實際持有」者（基金前十大或本家 ETF 前十大）→ {代碼: 清單列}。"""
    return {r["code"]: r for r in watch if r["funds"] or r["etfs"]}


def tw_codes(item: str) -> list[str]:
    """行事曆項目內的台股代碼（「聯發科（2454）、日月光投控（3711）法說會」→ ['2454', '3711']）。"""
    return _TW_ITEM_CODE.findall(item or "")


def retag_tw(rows: list[dict], codes: set[str]) -> list[dict]:
    """舊版型把台股公司事件寫在「財報：」（如「財報：台積電（2330）Q3法說會」）——代碼在觀察
    清單內者改歸「台股」。只認清單內代碼：日股代號也是 4 碼（東京威力 8035），不可單憑碼長判斷。"""
    for r in rows:
        if r.get("region") == "財報" and any(c in codes for c in tw_codes(r.get("item"))):
            r["region"] = "台股"
    return rows


def tw_watch_block(watch: list[dict]) -> str:
    """行事曆提示包的「台股公司觀察清單」段；清單空（落檔讀不到）回空字串、整段略過。"""
    if not watch:
        return ""
    held = [r for r in watch if r["funds"] or r["etfs"]]
    cap = [r for r in watch if r["cap"] and not (r["funds"] or r["etfs"])]

    def fmt(r: dict) -> str:
        tag = "、".join(([f"基金×{r['funds']}"] if r["funds"] else []) + r["etfs"])
        return f"{r['name']}（{r['code']}）" + (f"［{tag}］" if tag else "")
    lines = ["【台股公司觀察清單（本週必查；由持股落檔自動產生）】"]
    if held:
        lines.append("· 復華持股（基金前十大檔數／本家 ETF；持有越多越優先）：" + "、".join(fmt(r) for r in held))
    if cap:
        lines.append(f"· 權值龍頭（{TW_CAP_ETF} 前十大）：" + "、".join(fmt(r) for r in cap))
    return "\n".join(lines)


def _parse_cal_rows(md: str) -> list[dict]:
    """把行事曆 markdown 表格解析成 [{date,item,region,cons,actual,prev,status}]。

    region＝項目前綴（美／歐／中／日／財報；無前綴如休市列為空字串），
    item＝去前綴後的項目名。"""
    rows: list[dict] = []
    for line in usnews.scrub(md or "").splitlines():
        s = line.strip()
        if not (s.startswith("|") and s.endswith("|")):
            continue
        cells = [c.strip() for c in s.strip("|").split("|")]
        if len(cells) < 6:
            continue
        if cells[0] in ("日期", "") or set(cells[0]) <= set("-: "):   # 表頭/分隔列
            continue
        item = cells[1]
        m = _REGION_RE.match(item)
        region = m.group(1) if m else ""
        if m:
            item = item[m.end():]
        rows.append({"date": cells[0], "item": item, "region": region,
                     "cons": cells[2], "actual": cells[3], "prev": cells[4],
                     "status": cells[5]})
    return rows


# ── 「待更新」與週末「上週結果」（2026-10-30 使用者：「總經的行事曆有資料沒更新到」）──
# 行事曆一天只在 06:35 寫一次：日期已過、狀態仍「未公布」的列，網頁原本照樣顯示「未公布」，
# 讀者分不出「還沒到公布時間」和「已經公布、還沒補上」（10/30 那份有 6 列）。週末版又只寫下一週，
# 上週五的結果（非農、日本 CPI…）從沒出現過。→ 列的結束日早於今天＝「待更新」；週末版保留上週
# 還沒有結果的列（日期早於本週一），網頁收合在「上週結果」（使用者：「上週結果放下面收合」）。
_MD = re.compile(r"(\d{1,2})/(\d{1,2})")
_MD_RANGE = re.compile(r"(\d{1,2})/(\d{1,2})\s*[–\-~～至到]\s*(?:(\d{1,2})/)?(\d{1,2})")


def _md_date(m: int, d: int, ref: date) -> date | None:
    y = ref.year + (1 if m == 1 and ref.month == 12 else 0) - (1 if m == 12 and ref.month == 1 else 0)
    try:
        return date(y, m, d)
    except ValueError:
        return None


def row_end_date(r: dict, ref: date) -> date | None:
    """列的結束日：日期欄 MM/DD；區間（「09/17–18」「10/26–10/29」）取後一天；項目文字寫了從同一天
    開始的區間（「二十屆五中全會（10/26–10/29）」）也取後一天——多日會議開完才有結果。
    年份照參考日（檔案日期）推：12 月的檔看到 01/xx＝隔年、1 月的檔看到 12/xx＝前一年。"""
    cell = str(r.get("date") or "")
    m = _MD_RANGE.search(cell)
    if m:
        return _md_date(int(m.group(3) or m.group(1)), int(m.group(4)), ref)
    m = _MD.search(cell)
    if not m:
        return None
    mo, dd = int(m.group(1)), int(m.group(2))
    for x in _MD_RANGE.finditer(str(r.get("item") or "")):
        if (int(x.group(1)), int(x.group(2))) == (mo, dd):
            return _md_date(int(x.group(3) or x.group(1)), int(x.group(4)), ref)
    return _md_date(mo, dd, ref)


def is_late(r: dict, ref: date, today: date) -> bool:
    """結束日早於今天、狀態不是「已公布」也不是「休市」＝待更新（公布時間已過、實際值還沒補上）。"""
    st = r.get("status") or ""
    if "已公布" in st or "休市" in st:
        return False
    end = row_end_date(r, ref)
    return bool(end and end < today)


def week_split(rows: list[dict], week_start: date | None, ref: date) -> tuple[list[dict], list[dict]]:
    """(本週列, 上週結果列)：日期早於本週一的列＝週末版帶過來的上週結果；讀不到週別＝全部算本週。"""
    if not week_start:
        return list(rows), []
    cur, prev = [], []
    for r in rows:
        m = _MD.search(str(r.get("date") or ""))
        d = _md_date(int(m.group(1)), int(m.group(2)), ref) if m else None
        (prev if d and d < week_start else cur).append(r)
    return cur, prev


def _cal_note(md: str) -> str:
    """取行事曆檔內 `>` 引言（通常含休市說明）。"""
    for line in usnews.scrub(md or "").splitlines():
        s = line.strip()
        if s.startswith(">"):
            return s.lstrip("> ").strip()
    return ""


# ── 行事曆「以昨日版為底稿」＋漂移偵測（資料可信度盤查 Phase 2，2026-10-13）──
# 盤查實測：同週相鄰兩日比對 79 組／1,387 列，日期變動 14 次（6 月貿易收支 08/04→08/05→08/04
# 來回翻）、已公布實際值改寫 19 次——每天從零重寫、只靠搜尋摘要，同一件事今天和昨天說法不同。
# 改為：提示包附上「同週昨日版」當底稿增修；日期／已公布數字要改須在「註」寫「修正：」並附來源，
# check_reports 比對昨日版擋下沒交代的改動。
_CAL_WEEK = re.compile(r"（(\d{1,2})/(\d{1,2})[–\-~～]")
_CAL_KEY_STRIP = re.compile(r"[\s（）()、，,．.：:\-—／/＊*「」]")
_CAL_NUM = re.compile(r"[-+−]?\d+(?:\.\d+)?")


def cal_week_start(md: str, file_date: date) -> date | None:
    """行事曆標題「（10/12–10/16）」→ 週一日期（跨年週以檔案日期推年份）。"""
    m = _CAL_WEEK.search(md or "")
    if not m:
        return None
    mo, d = int(m.group(1)), int(m.group(2))
    y = file_date.year + (mo == 1 and file_date.month == 12) - (mo == 12 and file_date.month == 1)
    try:
        return date(y, mo, d)
    except ValueError:
        return None


def target_week_start(today: date) -> date:
    """今日行事曆該涵蓋哪一週：平日＝本週一；週末＝下週一（同實際產出慣例）。"""
    wd = today.weekday()
    return today - timedelta(days=wd) if wd < 5 else today + timedelta(days=7 - wd)


def prior_cal(today: date, week_start: date | None = None, cal_dir: Path | None = None) -> tuple[date, str] | None:
    """同一週、日期早於 today 的最新一份行事曆 → (檔案日期, md)；週一第一份或找不到回 None。"""
    ws = week_start or target_week_start(today)
    for f in sorted((cal_dir or CAL_DIR).glob("*.md"), reverse=True):
        m = re.match(r"(\d{4}-\d{2}-\d{2})\.md$", f.name)
        if not m:
            continue
        fdate = date.fromisoformat(m.group(1))
        if fdate >= today:
            continue
        if fdate < ws - timedelta(days=3):          # 比該週前一個週五還早＝不會是同週版本
            break
        md = f.read_text(encoding="utf-8")
        if cal_week_start(md, fdate) == ws:
            return fdate, md
    return None


def last_week_cal(today: date, cal_dir: Path | None = None) -> tuple[date, str] | None:
    """新一週的第一份用（週末版；週末不跑時是週一那份）：上一週（本週＝target_week_start）最後一版行事曆 → (檔案日期, md)；找不到回 None。"""
    ws = target_week_start(today) - timedelta(days=7)
    for f in sorted((cal_dir or CAL_DIR).glob("*.md"), reverse=True):
        m = re.match(r"(\d{4}-\d{2}-\d{2})\.md$", f.name)
        if not m:
            continue
        fdate = date.fromisoformat(m.group(1))
        if fdate >= today:
            continue
        if fdate < ws - timedelta(days=3):
            break
        md = f.read_text(encoding="utf-8")
        if cal_week_start(md, fdate) == ws:
            return fdate, md
    return None


def lastweek_needed(md: str, fdate: date) -> list[dict]:
    """新一週第一份必帶的上週列：日期在上週五（週一＋4），或狀態仍「未公布」的列（休市列不帶）。"""
    ws = cal_week_start(md, fdate)
    if not ws:
        return []
    fri = ws + timedelta(days=4)
    out = []
    for r in _parse_cal_rows(md):
        st = r.get("status") or ""
        if "休市" in st:
            continue
        m = _MD.search(str(r.get("date") or ""))
        d = _md_date(int(m.group(1)), int(m.group(2)), fdate) if m else None
        if "已公布" not in st or d == fri:
            out.append(r)
    return out


CAL_LASTWEEK_RULE = """【新一週的第一份：保留上週結果（2026-10-30 起；使用者：「上週結果放下面收合」）】
週末那份寫下一週，週末沒有出報告時週一那份就是新一週的第一份；另外把上週還沒有結果的列帶過來，**放在表格最後**（網頁會收合在「上週結果」）：
  ① 帶哪些：上週最後一版裡**日期在上週五的列**，以及上週**狀態仍「未公布」的列**；日期、項目文字照抄（不要改寫）；
     上週已公布的其他列不必帶；
  ② 每一列查證後填實際值、狀態改「已公布」（以官方新聞稿為準；談話、會議、法說填一句要點）；
     真的查不到才維持「未公布」，並在「註」寫原因（延期／取消／官方沒有數字）；
  ③ 這些上週列**不算進 30 列上限**，也不算台灣數據 4 列、台股 8 列的上限；內容 QA 會檢查有沒有帶齊。
"""


def cal_key(r: dict) -> str:
    return _CAL_KEY_STRIP.sub("", (r.get("region") or "") + (r.get("item") or ""))


def _nums(s: str) -> list[str]:
    return [x.replace("−", "-").replace("+", "") for x in _CAL_NUM.findall(s or "")]


def _num_eq(x: str, y: str) -> bool:
    """精度不同時以較粗的位數比（727 萬 vs 727.1 萬＝同一個數）。"""
    dec = min(len(x.split(".")[1]) if "." in x else 0, len(y.split(".")[1]) if "." in y else 0)
    return round(float(x), dec) == round(float(y), dec)


def _nums_kept(old: list[str], new: list[str]) -> bool:
    """昨日版的每個數字今天都還在＝沒改動（換順序、補充細節都不算；舊數字消失才算改了事實）。"""
    return all(any(_num_eq(x, y) for y in new) for x in old)


def _is_data_row(r: dict) -> bool:
    """數據列（有數字前值／預期，或實際值本身就是數字開頭）才比數字；談話／會議要點裡的數字是附帶的。"""
    return bool(_nums(r.get("prev")) or _nums(r.get("cons")) or _CAL_NUM.match((r.get("actual") or "").strip()))


def cal_drift(prev_md: str, cur_md: str) -> list[dict]:
    """同週兩版行事曆比對：同一列（前綴＋項目正規化後相同）的日期改了、已公布實際值的數字改了、
    或已公布退回未公布 → [{key, item, kind, old, new}]。只比數字（「55.6」→「55.6%」、談話要點換句話說
    都不算改動），項目改寫成另一種說法時對不上就不比（fail-open）。休市列不比。"""
    prev = {cal_key(r): r for r in _parse_cal_rows(prev_md) if "休市" not in r["status"]}
    out = []
    for r in _parse_cal_rows(cur_md):
        if "休市" in r["status"]:
            continue
        p = prev.get(cal_key(r))
        if not p:
            continue
        if p["date"] != r["date"]:
            out.append({"key": cal_key(r), "item": r["item"], "kind": "日期", "old": p["date"], "new": r["date"]})
        if "已公布" in p["status"]:
            if "已公布" not in r["status"]:
                out.append({"key": cal_key(r), "item": r["item"], "kind": "狀態", "old": "已公布", "new": r["status"]})
            elif (_is_data_row(p) and _nums(p["actual"]) and _nums(r["actual"])
                  and not _nums_kept(_nums(p["actual"]), _nums(r["actual"]))):
                out.append({"key": cal_key(r), "item": r["item"], "kind": "實際值", "old": p["actual"], "new": r["actual"]})
    return out


def drift_explained(d: dict, md: str) -> bool:
    """「註」裡有一行寫「修正」且提到該項目（項目正規化後前 4 字）＝有交代。"""
    tag = _CAL_KEY_STRIP.sub("", d["item"])[:4]
    return any("修正" in ln and tag in _CAL_KEY_STRIP.sub("", ln) for ln in (md or "").splitlines()
               if not ln.lstrip().startswith("|"))


# ── 已過公布時間必補（docs/macrocal_fill_plan.md 第四段，2026-10-31 起）──
# 第一段讓網頁誠實標「待更新」、第二段讓 CI 把抓得到的官方數字當晚補上（arm/calfill.py）；其餘八成
# （法說、財報、會議、談話、日歐中數據）只能靠早上的 Claude。提示包把底稿裡「已過公布時間、實際值還空白」
# 的列逐列列出，內容 QA 擋「今天的檔還有這種列、註也沒寫原因」。
_LATE_NOTE = re.compile(r"待補|延期|延後|取消|改期")


def late_rows(md: str, fdate: date, today: date) -> list[dict]:
    """已過公布時間、狀態還不是已公布／休市的列（is_late；年份照檔案日期推）。"""
    return [r for r in _parse_cal_rows(md) if is_late(r, fdate, today)]


def late_explained(r: dict, md: str) -> bool:
    """「註」裡有一行寫「待補／延期／延後／取消／改期」且提到該項目（項目正規化後前 4 字）＝有交代。"""
    tag = _CAL_KEY_STRIP.sub("", r["item"])[:4]
    return any(_LATE_NOTE.search(ln) and tag in _CAL_KEY_STRIP.sub("", ln)
               for ln in (md or "").splitlines() if not ln.lstrip().startswith("|"))


def late_block(today: date, base: tuple[date, str] | None) -> str:
    """提示包「已過公布時間、實際值還空白」段：底稿（同週昨日版；週六＝上週最後一版）的這種列逐列列出，
    加上底稿「註」裡 CI 留下的「官方核對」行。都沒有＝空字串。"""
    if not base:
        return ""
    fdate, md = base
    rows = late_rows(md, fdate, today)
    checks = [ln.strip() for ln in md.splitlines() if ln.strip().startswith("-") and "官方核對" in ln]
    if not rows and not checks:
        return ""
    out = []
    if rows:
        out += [f"【已過公布時間、實際值還空白（底稿 {fdate:%m/%d} 版算出；2026-10-31 起內容 QA 會擋）】",
                "下面每一列今天都要處理：查證後填實際值、狀態改「已公布」（數據以官方新聞稿為準；法說、財報、會議、談話填一句要點）；",
                "真的查不到才維持「未公布」，並在「註」加一行「待補：{項目}——原因（延期／取消／官方沒有數字／查無公開結果）」。"]
        out += [f"· {r['date']} {r['region'] + '：' if r['region'] else ''}{r['item']}" for r in rows]
    if checks:
        out += ["【底稿的「官方核對」】CI 用官方序列核對到表上的數字和官方不同：以官方為準改正表上的數字，",
                "那一行刪掉、改寫成「修正：{項目}——原 X 改為 Y（官方）」："]
        out += [f"  {ln}" for ln in checks]
    return "\n".join(out) + "\n"


CAL_CARRY_RULE = """【以昨日版為底稿增修（2026-10-13 起；同一週才適用）】
下方附「同週昨日版」行事曆——**在它上面增修，不要整份重寫**：
  ① 已列的事件保留原寫法（項目文字不要換說法），除非事件取消或改期；
  ② 日期與「已公布」列的實際值**不得改動**，除非官方修正／改期——改動時必須在表下「註」加一行
     「修正：{項目}——原 X 改為 Y（來源：官方新聞稿或兩家主流媒體）」，沒寫「修正：」的改動內容 QA 會擋；
  ③ 今天才公布的事件：狀態改「已公布」、填實際值（以官方新聞稿為準）；新事件照版型補列（守總列數上限）。
  ④ **底稿只是起點、不是清單上限**：每天仍要重新搜「今天起到週五」新排定的事件，尤其是央行首長談話
     （見版型精簡規則⑤）——只更新底稿已列的實際值、不再掃新事件，就會漏掉週中才公布行程的談話。
"""


# ── 核心排程錨（資料可信度盤查 Phase 3，2026-10-13）──
# 盤查：行事曆日期全靠搜尋摘要（彙整站行事曆＋媒體），央行會議與重大數據的日期也會來回翻。
# 改為：核心事件（各國央行決議、美國 CPI／非農、台灣官方數據）以 config/official_schedule.json 為準——
# 每筆附來源與層級（official＝官方排程頁／主管機關新聞稿；secondary＝兩家主流媒體一致，使用者同意可收）。
# 提示包帶「本週排程錨」、內容 QA 擋「核心事件沒列／日期不同」。檔案讀不到＝整段略過（fail-open）。
SCHEDULE_PATH = ROOT / "config" / "official_schedule.json"
_LEVEL = {"official": "官方", "secondary": "可信次級"}


def load_schedule(path: Path | None = None) -> list[dict]:
    try:
        doc = json.loads((path or SCHEDULE_PATH).read_text(encoding="utf-8"))
    except Exception:
        return []
    out = []
    for e in doc.get("events") or []:
        try:
            out.append({**e, "d": date.fromisoformat(e["date"])})
        except Exception:
            continue
    return sorted(out, key=lambda e: e["d"])


def week_anchors(week_start: date, events: list[dict] | None = None) -> list[dict]:
    """該週（週一～週五）的排程錨。"""
    evs = load_schedule() if events is None else events
    return [e for e in evs if week_start <= e["d"] <= week_start + timedelta(days=4)]


def anchor_matches(ev: dict, row: dict) -> bool:
    """行事曆列是否為該排程事件：前綴相同，且 match 任一組關鍵詞全數出現在項目裡。"""
    if (row.get("region") or "") != ev.get("region"):
        return False
    item = (row.get("item") or "").upper()

    def hit(k: str) -> bool:
        # 月份詞要整詞比：「1月」不可命中「11月」、「2月」不可命中「12月」
        if re.fullmatch(r"\d{1,2}月", k):
            return re.search(rf"(?<!\d){k}", item) is not None
        return k.upper() in item
    return any(all(hit(k) for k in grp) for grp in ev.get("match") or [])


def schedule_block(week_start: date, events: list[dict] | None = None) -> str:
    """提示包「本週核心排程錨」段；該週沒有錨＝空字串。"""
    evs = week_anchors(week_start, events)
    if not evs:
        return ""
    wd = "一二三四五六日"
    lines = ["【本週核心排程錨（config/official_schedule.json；日期以此為準、這些事件必列）】"]
    for e in evs:
        t = f"——{e['time']}" if e.get("time") else ""
        lines.append(f"· {e['d']:%m/%d}（週{wd[e['d'].weekday()]}）{e['region']}：{e['item']}{t}"
                     f"［{_LEVEL.get(e.get('level'), e.get('level') or '')}］")
    lines.append("若查到主管機關正式改期，照官方日期寫，並在表下「註」加「修正：{項目}——改期（來源）」。")
    return "\n".join(lines)


def load_calendar() -> dict | None:
    """dashboard 用：最新一份本週行事曆 {date, md, rows, note, title}。"""
    if not CAL_DIR.exists():
        return None
    dates = sorted({m.group(1) for f in CAL_DIR.glob("*.md")
                    if (m := re.match(r"(\d{4}-\d{2}-\d{2})\.md$", f.name))}, reverse=True)
    if not dates:
        return None
    d = dates[0]
    md = (CAL_DIR / f"{d}.md").read_text(encoding="utf-8")
    title = next((ln.lstrip("# ").strip() for ln in md.splitlines()
                  if ln.startswith("#")), "本週重點財經行事曆")
    rows = retag_tw(_parse_cal_rows(md), {r["code"] for r in tw_watch()})
    fdate = date.fromisoformat(d)
    ws = cal_week_start(md, fdate)
    cur, prev = week_split(rows, ws, fdate)
    return {"date": d, "md": md, "rows": cur, "prev_rows": prev, "week_start": ws,
            "note": _cal_note(md), "title": title}


def load_latest() -> dict | None:
    """dashboard 用：最新一份總經／政策面新聞 {date, md, banned_hits}。"""
    if not NEWS_DIR.exists():
        return None
    dates = sorted({m.group(1) for f in NEWS_DIR.glob("*.md")
                    if (m := re.match(r"(\d{4}-\d{2}-\d{2})\.md$", f.name))}, reverse=True)
    if not dates:
        return None
    d = dates[0]
    md = (NEWS_DIR / f"{d}.md").read_text(encoding="utf-8")
    return {"date": d, "md": md, "banned_hits": usnews.compliance_scan(md)}


def us_session_date(today: date | None = None) -> date:
    """沿用 usnews：台北日期 → 對應昨夜美股交易日。"""
    return usnews.us_session_date(today)
