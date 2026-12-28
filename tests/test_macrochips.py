"""macrochips（總經・籌碼數據「市場溫度計」）：合併鐵則／取數／解析／儀表板渲染。"""
import json

from arm import macrochips as mc
from arm import fund_dashboard as fd


def _doc(series):
    return {"as_of": "2026-07-23 06:50", "series": series, "src": {}}


# ── 合併鐵則 ─────────────────────────────────────────────────────

def test_merge_keeps_old_when_new_empty():
    old = {"2026-07-21": 17.05, "2026-07-22": 16.64}
    assert mc._merge(old, {}) == old


def test_merge_new_overwrites_same_date_and_none_never_written():
    old = {"2026-07-22": 16.0}
    out = mc._merge(old, {"2026-07-22": 16.64, "2026-07-23": None})
    assert out == {"2026-07-22": 16.64}


def test_merge_trims_to_keep():
    old = {f"2026-{m:02d}-{i:02d}": float(i) for m in (1, 2) for i in range(1, 29)}
    new = {f"2026-03-{i:02d}": float(i) for i in range(1, 29)}
    out = mc._merge(old, new)
    assert len(out) == mc._KEEP
    assert max(out) == "2026-03-27"          # 留最近、汰最舊；3/28 是週六，不收


def test_weekend_points_are_dropped_everywhere():
    """2026-12-20（週日）的布蘭特 87.8：近 5 日少看一天、週一的漲跌變成和週日比。存過的也清掉、讀的時候也不看。"""
    s = {"2026-12-18": 90.02, "2026-12-20": 87.8, "2026-12-21": 90.61}
    assert mc._merge(s, {"2026-12-19": 1.0, "2026-12-22": 91.52}) == {"2026-12-18": 90.02, "2026-12-21": 90.61, "2026-12-22": 91.52}
    doc = {"series": {"usdtwd": s}}
    assert mc.day_change(doc, "usdtwd") == 0.59 and mc.points(doc, "usdtwd") == [90.02, 90.61]
    assert "us10y" in mc._CLOSE_ONLY                                           # 12/10、12/14、12/15 晚上存過盤中值


def test_save_never_wipes_nonempty_file(tmp_path, monkeypatch):
    fp = tmp_path / "macro_chips.json"
    monkeypatch.setattr(mc, "DATA_FP", fp)
    mc.save(_doc({"vix": {"2026-07-22": 16.64}}))
    mc.save(_doc({k: {} for k in mc.ALL_KEYS}))          # 全空 doc → 不覆寫
    kept = json.loads(fp.read_text(encoding="utf-8"))
    assert kept["series"]["vix"] == {"2026-07-22": 16.64}


# ── 儀表板取數 ────────────────────────────────────────────────────

_S = _doc({"inst_total": {"2026-07-16": -431.4, "2026-07-17": -2617.2, "2026-07-20": 5.0,
                          "2026-07-21": 164.1, "2026-07-22": 319.4},
           "vix": {"2026-07-21": 17.05, "2026-07-22": 16.64}})


def test_latest_and_day_change():
    assert mc.latest(_S, "vix") == ("2026-07-22", 16.64)
    assert mc.day_change(_S, "vix") == -0.41
    assert mc.day_change(_S, "brent") is None            # 無序列 → None


def test_sum_and_change_n():
    assert mc.sum_n(_S, "inst_total", 5) == -2560.1      # 近5日累計
    assert mc.sum_n(_S, "inst_total", 6) is None         # 不足 n 筆不以偏概全
    assert mc.change_n(_S, "vix", 5) is None


def test_points_ordered():
    assert mc.points(_S, "inst_total", 3) == [5.0, 164.1, 319.4]


def test_norm_yield_handles_both_conventions():
    # ^TNX 回百分比本身（4.657）→ 原樣；回 ×10（46.57）→ ÷10。防 07-23 的 0.4657 坑。
    assert mc._norm_yield(4.657) == 4.657
    assert mc._norm_yield(46.57) == 4.657
    assert mc._norm_yield(0.46) == 0.46      # 極低但仍 <20 → 不動（不會誤除）


def test_vix_level_thresholds():
    assert mc.vix_level(12.0)[0] == "平靜"
    assert mc.vix_level(16.6)[0] == "正常"
    assert mc.vix_level(25.0)[0] == "偏高"
    assert mc.vix_level(35.0)[0] == "恐慌"
    assert mc.vix_level(None) is None


# ── 官方端點解析（離線 fixture） ──────────────────────────────────

def test_twse_margin_parse(monkeypatch):
    doc = {"stat": "OK", "tables": [
        {"data": [["融資(交易單位)", "1,000", "2,000", "10", "500,000", "480,000"],
                  ["融券(交易單位)", "3,000", "1,000", "20", "236,300", "210,900"],
                  ["融資金額(仟元)", "9,000,000", "27,900,000", "100", "587,962,000", "569,036,000"]]}]}
    monkeypatch.setattr(mc.factcheck, "_get_json", lambda url: doc)
    from datetime import date
    fin, short = mc._twse_margin(date(2026, 7, 20))
    assert fin == 5690.4            # 仟元 → 億
    assert short == 210900          # 融券餘額（張）


def test_taifex_tx_foreign_parse(monkeypatch):
    rows = [["日期", "契約", "身份別", "多方口數", "多方金額", "空方口數", "空方金額",
             "多空淨額口數", "多空淨額金額", "多方未平倉", "多方未平倉金額",
             "空方未平倉", "空方未平倉金額", "未平倉淨額口數", "未平倉淨額金額"],
            ["2026/07/21", "臺股期貨", "外資", "60000", "100", "70000", "120",
             "-10000", "-20", "90000", "500", "176189", "900", "-86189", "-400"],
            ["2026/07/21", "臺股期貨", "自營商", "1", "1", "1", "1",
             "0", "0", "1", "1", "1", "1", "0", "0"]]
    monkeypatch.setattr(mc, "_taifex_csv", lambda url, body, diag=None: rows)
    from datetime import date
    out = mc._taifex_tx_foreign(date(2026, 7, 14), date(2026, 7, 22), now_hour=23)
    assert out == {"2026-07-21": -86189.0}     # 外資列、倒數第2個整數欄＝未平倉淨額


def test_taifex_tx_foreign_skips_zero(monkeypatch):
    # 今日盤中未結算 → 外資列全 0；不可寫入（踩過：CI 於 7/23 把外資淨部位讀成 0）
    rows = [["2026/07/23", "臺股期貨", "外資", "0", "0", "0", "0",
             "0", "0", "0", "0", "0", "0", "0", "0"]]
    monkeypatch.setattr(mc, "_taifex_csv", lambda url, body, diag=None: rows)
    from datetime import date
    assert mc._taifex_tx_foreign(date(2026, 7, 23), date(2026, 7, 23), now_hour=23) == {}


def test_taifex_pc_ratio_parse(monkeypatch):
    rows = [["日期", "賣權成交量", "買權成交量", "買賣權成交量比率%",
             "賣權未平倉量", "買權未平倉量", "買賣權未平倉量比率%"],
            ["2026/07/22", "500000", "600000", "83.33", "300000", "280000", "107.14"]]
    monkeypatch.setattr(mc, "_taifex_csv", lambda url, body, diag=None: rows)
    from datetime import date
    out = mc._taifex_pc_ratio(date(2026, 7, 14), date(2026, 7, 22))
    assert out == {"2026-07-22": 107.14}


# ── 儀表板渲染 ────────────────────────────────────────────────────

def test_macro_data_view_renders_values_and_spark():
    html = fd._macro_data_view(_S)
    assert "VIX 恐慌指數" in html and "16.64" in html
    assert "三大法人買賣超" in html and "+319.4 億" in html
    assert "<svg" in html                                  # sparkline
    assert "正常" in html                                  # VIX 狀態標籤
    # 無資料指標整列不列、不留空格
    assert "布蘭特原油" not in html
    # 每列統一：來源連結為下方小「官方↗」；名稱非粗體純文字
    assert "官方↗" in html and 'class="mdslsm"' in html
    assert 'class="mdgname"' in html
    assert "finance.yahoo.com/quote/%5EVIX" in html        # 全球指標連 Yahoo
    assert "twse.com.tw/zh/trading/foreign/bfi82u.html" in html   # 台股籌碼連證交所


def test_inst_group_expandable_with_breakdown():
    doc = _doc({"inst_total": {"2026-07-21": 164.1, "2026-07-22": 319.4},
                "inst_foreign": {"2026-07-22": 173.4},
                "inst_trust": {"2026-07-22": 169.9},
                "inst_dealer": {"2026-07-22": -24.0}})
    html = fd._md_inst_group_html(doc)
    # 主列名稱＝大範圍展開鈕（好按、不誤觸連結），來源另做小「官方↗」
    assert 'class="mdtogbtn"' in html and 'data-grp="inst"' in html
    assert "官方↗" in html
    for name in ("外資及陸資", "投信", "自營商"):                      # 三分項子列
        assert name in html
    assert 'class="mdsub"' in html
    assert "+173.4 億" in html and "+169.9 億" in html and "-24.0 億" in html


def test_global_rows_have_units():
    html = fd._macro_data_view(_doc({"vix": {"2026-07-22": 16.64},
                                     "usdtwd": {"2026-07-21": 32.3, "2026-07-22": 32.4},
                                     "dxy": {"2026-07-22": 101.1}}))
    assert "32.400 元" in html and "101.10 點" in html    # 美元/台幣＝元、DXY＝點


def test_twse_inst_all_parse(monkeypatch):
    doc = {"stat": "OK", "data": [
        ["自營商(自行買賣)", "1", "2", "-3455000000"],
        ["自營商(避險)", "1", "2", "1057000000"],
        ["投信", "1", "2", "16992000000"],
        ["外資及陸資(不含外資自營商)", "1", "2", "17343000000"],
        ["合計", "1", "2", "31938000000"]]}
    monkeypatch.setattr(mc.factcheck, "_get_json", lambda url: doc)
    from datetime import date
    out, src = mc._twse_inst_all(date(2026, 7, 22))
    assert out["foreign"] == 173.43 and out["trust"] == 169.92
    assert out["dealer"] == -23.98 and out["total"] == 319.38
    assert src == "twse:BFI82U"          # 官方可得時不得改用備援


def test_twse_inst_all_falls_back_when_official_down(monkeypatch):
    """官方 rwd 掛掉時：走備援鏈，且來源標籤要能區分官方／非官方
    （2026-08-03 使用者：「官方抓不到就抓其他來源」，但官方永遠優先）。"""
    from datetime import date
    monkeypatch.setattr(mc.factcheck, "_get_json", lambda url: None)      # rwd 不可得
    monkeypatch.setattr(mc, "_inst_from_openapi", lambda d, diag: None)   # 官方備援也不可得
    monkeypatch.setattr(mc, "_inst_from_thirdparty",
                        lambda d, diag: {"foreign": 1.0, "trust": 2.0,
                                         "dealer": 3.0, "total": 6.0})
    out, src = mc._twse_inst_all(date(2026, 7, 22))
    assert out["total"] == 6.0
    assert "非官方" in src               # 第三方值必須標示，不可冒充官方
    # 三源皆不可得 → 回 None（沿用既有序列，絕不寫入猜測值）
    monkeypatch.setattr(mc, "_inst_from_thirdparty", lambda d, diag: None)
    assert mc._twse_inst_all(date(2026, 7, 22)) == (None, "")


def test_macro_data_view_empty_hint():
    assert "尚無市場數據" in fd._macro_data_view(None)
    assert "尚無市場數據" in fd._macro_data_view(_doc({k: {} for k in mc.ALL_KEYS}))


def test_spark_degenerate():
    assert fd._spark([1.0]) == '<span class="na">—</span>'
    assert "<svg" in fd._spark([1.0, 1.0])                # 純平序列不當機（rng=0 防呆）


# ── 外資臺股期貨(TX)淨部位：口徑鎖定與版式容錯（2026-07-29 序列靜默凍結 6 天的回歸測試） ──

_TX_HEADER = ["日期", "商品名稱", "身份別", "多方交易口數", "多方契約金額", "空方交易口數",
              "空方契約金額", "多空淨額交易口數", "多空淨額契約金額", "多方未平倉口數",
              "多方未平倉契約金額", "空方未平倉口數", "空方未平倉契約金額",
              "多空淨額未平倉口數", "多空淨額未平倉契約金額"]


def _tx_row(d, prod, ident, net):
    return [d, prod, ident, "1", "2", "3", "4", "-2", "-2", "10", "20", "30", "40", net, "-5"]


def test_tx_rows_locks_to_taiex_futures_and_foreign():
    """只認「臺股期貨（大台）＋外資」：小台列、外資自營商列都不可混入。

    使用者 2026-07-29 回報數字對不上——彙整站常以「大台＋小台＋微台合計」揭露，
    舊解析只看「列中有外資」，期交所若忽略 commodityId 就會安靜讀到別的契約。"""
    rows = [_TX_HEADER,
            _tx_row("2026/07/28", "臺股期貨", "外資", "-82255"),
            _tx_row("2026/07/28", "小型臺指期貨", "外資", "9999"),
            _tx_row("2026/07/28", "電子期貨", "外資", "-279"),
            _tx_row("2026/07/27", "臺股期貨", "外資自營商", "-111")]
    assert mc._tx_rows_to_series(rows) == {"2026-07-28": -82255.0}


def test_tx_rows_carry_commodity_across_rowspan_blank():
    """商品名在官方版式是 rowspan——CSV 常只出現在該商品首列（自營商），
    其餘身份別留空。若不延續「最後見到的商品名」，外資列會被整批丟棄（回空序列）。"""
    rows = [_TX_HEADER,
            _tx_row("2026/07/28", "臺股期貨", "自營商", "-20"),
            _tx_row("2026/07/28", "", "投信", "5"),
            _tx_row("2026/07/28", "", "外資", "-82255")]
    assert mc._tx_rows_to_series(rows) == {"2026-07-28": -82255.0}


def test_tx_rows_skip_zero_sentinel():
    """0＝盤中未結算的哨兵（2026-07-23 踩過：最新值變「淨多 0 口」、走勢尾端插歸零）。"""
    rows = [_TX_HEADER, _tx_row("2026/07/29", "臺股期貨", "外資", "0")]
    assert mc._tx_rows_to_series(rows) == {}


def test_last_settled_clamps_to_settled_session():
    """期交所盤後 15:00 才有當日資料；查詢結束日帶到未結算當日是序列停更的最可疑主因。"""
    from datetime import date
    assert mc._last_settled(date(2026, 7, 29), 9) == date(2026, 7, 28)   # 盤中 → 前一日
    assert mc._last_settled(date(2026, 7, 29), 16) == date(2026, 7, 29)  # 盤後 → 當日
    assert mc._last_settled(date(2026, 7, 27), 9) == date(2026, 7, 24)   # 週一盤中 → 上週五


def test_missing_weekdays_includes_today_after_publish_hour():
    """2026-08-03 根因：舊版從 i=1 起算 → **今天永遠被排除**，盤後場次（15:40／22:05）
    從不抓當日三大法人與融資融券，當日值要等隔天早上才補，看起來像「證交所抓不到」。"""
    from datetime import date
    series = {"2026-07-31": 873.1, "2026-07-30": -495.4}
    today = date(2026, 8, 3)                      # 週一
    # 未過公布時點 → 不含今天（不對尚未公布的資料發請求，也避免誤觸第三方備援）
    assert today not in mc._missing_weekdays(series, today, now_hour=9, today_after=15)
    # 已過公布時點 → 含今天，且排在最前面（優先補當日）
    got = mc._missing_weekdays(series, today, now_hour=15, today_after=15)
    assert got[0] == today
    # 不給門檻時維持舊行為（只補歷史日），確保其他呼叫端不受影響
    assert today not in mc._missing_weekdays(series, today)
    # 已在序列中的日期不重抓
    assert date(2026, 7, 31) not in got


def test_flow_split_into_own_table_with_explicit_headers():
    """2026-08-03 使用者定案：買賣超（流量）與水準值**拆成兩張表**，「近5日」在每張表內
    只有一種意思。流量表欄頭＝當日買賣超｜近5日累計；且不再顯示「前日」值（會與當日值
    搶焦點——08/03 實例：當日 −165.2 旁的紅色「前日 +873.1」被誤讀成今天買超）。"""
    import re
    doc = _doc({"inst_total": {"2026-07-28": -1176.0, "2026-07-29": -351.4,
                               "2026-07-30": -495.4, "2026-07-31": 873.1,
                               "2026-08-03": -165.2}})
    html = fd._macro_data_view(doc)
    assert "當日買賣超" in html and "近5日累計" in html   # 流量表欄頭
    assert "法人買賣超" in html and "水準值" in html      # 兩張表的小標
    assert "資料日" in html
    row = re.search(r"三大法人買賣超.*?</tr>", html, re.S).group(0)
    assert "前日" not in row                              # 前日值已移除
    cell = re.search(r'<td class="mdchg">(.*?)</td>', row, re.S).group(1)
    assert "-1,314" in cell or "-1314" in cell            # 近5日累計＝五日相加


def test_level_row_keeps_daychange_semantics():
    """水準值列（VIX 等）維持「日變化／近5日變化」語意，不得混入流量表的欄位。"""
    import re
    html = fd._macro_data_view(_doc({"vix": {"2026-07-21": 17.05, "2026-07-22": 16.64}}))
    assert "VIX" in html and "資料日" in html
    row = re.search(r"VIX 恐慌指數.*?</tr>", html, re.S).group(0)
    assert "近5日累計" not in row and "前日" not in row      # 水準值列不掛流量欄位
    assert "-0.41" in row                                    # 真的日變化（17.05→16.64）


def test_inst_refetches_latest_present_day_for_revision(monkeypatch):
    """盤後修正回補（2026-08-05 踩坑）：08-04 盤後 15:33 抓到早期快照合計 1.1 億、
    證交所後補外資自營商後修正為 20.0 億——序列最新一天每輪重抓一次，讓修正值覆蓋。"""
    from datetime import date
    from arm import macrochips as mc
    asked = []

    def fake_inst(d, diag=None):
        asked.append(d.isoformat())
        return ({"foreign": -57.3, "trust": 252.7, "dealer": -194.3, "total": 20.0489},
                "twse:BFI82U")

    monkeypatch.setattr(mc, "_twse_inst_all", fake_inst)
    monkeypatch.setattr(mc, "_yahoo_series", lambda *a, **k: {})
    monkeypatch.setattr(mc, "_twse_margin", lambda d: None)
    monkeypatch.setattr(mc, "_taifex_tx_foreign", lambda *a, **k: {})
    monkeypatch.setattr(mc, "_taifex_pc_ratio", lambda *a, **k: {})
    monkeypatch.setattr(mc.clock, "today_tw", lambda: date(2026, 8, 5))
    monkeypatch.setattr(mc.clock, "now_tw", lambda: __import__("datetime").datetime(2026, 8, 5, 11, 0))
    monkeypatch.setattr(mc, "load", lambda: {"series": {
        "inst_total": {"2026-08-01": 873.1, "2026-08-04": 1.1},
        "inst_foreign": {"2026-08-04": -57.3}, "inst_trust": {"2026-08-04": 252.7},
        "inst_dealer": {"2026-08-04": -194.3}}})
    doc = mc.fetch()
    assert "2026-08-04" in asked                         # 已在序列裡的最新一天仍被重抓
    assert doc["series"]["inst_total"]["2026-08-04"] == 20.0   # 官方修正值覆蓋（round 1 位）


def _fake_chart(monkeypatch, mc, ts, closes, reg_start, reg_end):
    import io
    doc = {"chart": {"result": [{"meta": {"currentTradingPeriod": {
        "regular": {"start": reg_start, "end": reg_end}}},
        "timestamp": ts, "indicators": {"quote": [{"close": closes}]}}]}}

    class _R(io.BytesIO):
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False
    monkeypatch.setattr(mc.urllib.request, "urlopen",
                        lambda *a, **k: _R(json.dumps(doc).encode()))


def test_yahoo_currency_keeps_its_day_in_summer(monkeypatch):
    """台幣匯率日線的時間戳是倫敦 00:00：夏令時間用 UTC 日期會早一天（7/6 的收盤掛在 7/5）。"""
    import io
    from datetime import datetime
    from zoneinfo import ZoneInfo
    from arm import macrochips as mc
    ts = [int(datetime(y, m, d, tzinfo=ZoneInfo("Europe/London")).timestamp()) for y, m, d in ((2026, 1, 5), (2026, 7, 6))]
    doc = {"chart": {"result": [{"meta": {"exchangeTimezoneName": "Europe/London", "gmtoffset": 0}, "timestamp": ts,
                                 "indicators": {"quote": [{"close": [32.1, 32.2]}]}}]}}
    monkeypatch.setattr(mc.urllib.request, "urlopen", lambda *a, **k: io.BytesIO(json.dumps(doc).encode()))
    assert mc._yahoo_series("TWD=X") == {"2026-01-05": 32.1, "2026-07-06": 32.2}


def test_yahoo_close_only_drops_intraday_bar(monkeypatch):
    """2026-09-23 踩坑：台北 02:00 班在美股盤中抓 ^SOX，當日 bar＝盤中價 12,617.21 被當收盤入檔
    （實際收盤 12,689.82）。交易時段中的 bar 一律不收，並記下日期供剔除舊值。"""
    import time
    from arm import macrochips as mc
    now = time.time()
    d1, d2 = int(now - 86400 * 2), int(now - 3600)       # 前一日收盤 bar、今日盤中 bar
    _fake_chart(monkeypatch, mc, [d1, d2], [12433.17, 12617.21], d2 - 60, now + 3600)
    out = mc._yahoo_series("^SOX", close_only=True)
    assert list(out.values()) == [12433.17]              # 盤中值不收
    assert mc._OPEN_BAR["^SOX"]                          # 記下盤中日供上層剔除
    # 非 close_only（油金匯等 24h 標的）照舊收最新價
    assert len(mc._yahoo_series("BZ=F")) == 2


def test_yahoo_close_only_keeps_bar_after_close(monkeypatch):
    import time
    from arm import macrochips as mc
    now = time.time()
    d2 = int(now - 7 * 3600)
    _fake_chart(monkeypatch, mc, [d2], [12689.82], d2 - 60, now - 3600)   # 時段已結束
    assert list(mc._yahoo_series("^SOX", close_only=True).values()) == [12689.82]
    assert "^SOX" not in mc._OPEN_BAR


def test_fetch_purges_previously_stored_intraday_value(monkeypatch):
    """先前班次已誤收的盤中值：本輪發現該日仍在盤中 → 從序列剔除（收盤後班次再寫入）。"""
    from datetime import date, datetime
    from arm import macrochips as mc

    def fake_y(sym, norm=None, close_only=False):
        mc._OPEN_BAR.pop(sym, None)
        if sym == "^SOX":
            mc._OPEN_BAR[sym] = "2026-09-22"
            return {"2026-09-21": 12433.17}
        return {}
    monkeypatch.setattr(mc, "_yahoo_series", fake_y)
    monkeypatch.setattr(mc, "_twse_inst_all", lambda d, diag=None: (None, "x"))
    monkeypatch.setattr(mc, "_twse_margin", lambda d: None)
    monkeypatch.setattr(mc, "_taifex_tx_foreign", lambda *a, **k: {})
    monkeypatch.setattr(mc, "_taifex_pc_ratio", lambda *a, **k: {})
    monkeypatch.setattr(mc.clock, "today_tw", lambda: date(2026, 9, 23))
    monkeypatch.setattr(mc.clock, "now_tw", lambda: datetime(2026, 9, 23, 2, 0))
    monkeypatch.setattr(mc, "load", lambda: {"series": {
        "sox": {"2026-09-21": 12433.17, "2026-09-22": 12538.74}}})
    doc = mc.fetch()
    assert doc["series"]["sox"] == {"2026-09-21": 12433.17}


def test_inst_holiday_zero_flows_not_written_and_orphans_purged(monkeypatch):
    """2026-09-25 中秋休市：來源只回投信／自營商 0.0、無合計 → 不得寫入；
    先前已誤收的孤兒值（合計沒有的日期）也要剔除。"""
    from datetime import date, datetime
    from arm import macrochips as mc

    def fake_inst(d, diag=None):
        if d == date(2026, 9, 25):
            return {"foreign": None, "trust": 0.0, "dealer": 0.0, "total": None}, "第三方(非官方)"
        return None, "x"
    monkeypatch.setattr(mc, "_yahoo_series", lambda *a, **k: {})
    monkeypatch.setattr(mc, "_twse_inst_all", fake_inst)
    monkeypatch.setattr(mc, "_twse_margin", lambda d: None)
    monkeypatch.setattr(mc, "_taifex_tx_foreign", lambda *a, **k: {})
    monkeypatch.setattr(mc, "_taifex_pc_ratio", lambda *a, **k: {})
    monkeypatch.setattr(mc.clock, "today_tw", lambda: date(2026, 9, 25))
    monkeypatch.setattr(mc.clock, "now_tw", lambda: datetime(2026, 9, 25, 16, 0))
    monkeypatch.setattr(mc, "load", lambda: {"series": {
        "inst_total": {"2026-09-24": -444.5},
        "inst_trust": {"2026-09-24": -128.2, "2026-09-25": 0.0},
        "inst_dealer": {"2026-09-24": 13.4, "2026-09-25": 0.0}}})
    s = mc.fetch()["series"]
    assert s["inst_trust"] == {"2026-09-24": -128.2}
    assert s["inst_dealer"] == {"2026-09-24": 13.4}
    assert "2026-09-25" not in s["inst_total"]


def test_inst_flows_valid():
    from arm import macrochips as mc
    assert mc._inst_flows_valid({"total": -444.5, "foreign": -329.6, "trust": -128.2, "dealer": 13.4})
    assert not mc._inst_flows_valid({"total": None, "trust": 0.0, "dealer": 0.0})
    assert not mc._inst_flows_valid({"total": 0.0, "foreign": 0.0, "trust": 0.0, "dealer": 0.0})


def test_open_day_always_marks_latest_futures_bar():
    """2026-11-20／11-23 踩坑：Yahoo 期貨最新那一根時而是最後成交價、時而是結算價，週末也會來回換
    （週五 11/20 布蘭特：週五晚 89.96 → 週六 92.57 結算 → 週日清晨 89.95）。不靠時間判斷，
    最新一天一律標「未結算」；有更新的一天出現時，前一天才算結算。"""
    from arm import macrochips as mc
    assert mc._open_day({"2026-11-18": 91.95, "2026-11-19": 90.05}) == "2026-11-19"
    assert mc._open_day({"2026-11-19": 91.98, "2026-11-20": 89.95}) == "2026-11-20"
    assert mc._open_day({}) is None


def test_fetch_writes_open_marker_for_futures_only(monkeypatch):
    from datetime import date, datetime
    from arm import macrochips as mc

    def fake_y(sym, norm=None, close_only=False):
        mc._OPEN_BAR.pop(sym, None)
        return {"BZ=F": {"2026-11-18": 91.95, "2026-11-19": 90.05},
                "GC=F": {"2026-11-19": 3624.3},
                "^SOX": {"2026-11-19": 9419.72}}.get(sym, {})
    monkeypatch.setattr(mc, "_yahoo_series", fake_y)
    monkeypatch.setattr(mc, "_twse_inst_all", lambda d, diag=None: (None, "x"))
    monkeypatch.setattr(mc, "_twse_margin", lambda d: None)
    monkeypatch.setattr(mc, "_taifex_tx_foreign", lambda *a, **k: {})
    monkeypatch.setattr(mc, "_taifex_pc_ratio", lambda *a, **k: {})
    monkeypatch.setattr(mc.clock, "today_tw", lambda: date(2026, 11, 20))
    monkeypatch.setattr(mc.clock, "now_tw", lambda: datetime(2026, 11, 20, 6, 0))
    monkeypatch.setattr(mc, "load", lambda: {"series": {}})
    doc = mc.fetch()
    assert doc["open"] == {"brent": "2026-11-19", "gold": "2026-11-19"}   # 費半不在此列
    assert doc["series"]["brent"]["2026-11-19"] == 90.05                  # 值照收（溫度計要最新價）
    assert mc.unsettled(doc, "brent") and not mc.unsettled(doc, "sox")
    # 隔天新的一根出現、舊的換成結算價 → 標記跟著移到新的一天
    doc["series"]["brent"]["2026-11-19"] = 91.98
    doc["series"]["brent"]["2026-11-20"] = 90.05
    assert not mc.unsettled(doc, "brent")


def test_thermometer_tags_unsettled_futures_day():
    """溫度計照舊顯示最新價，最新一天還沒結算時標「未結算」（2026-11-20）。"""
    d = _doc({"brent": {"2026-11-18": 91.95, "2026-11-19": 90.05},
              "gold": {"2026-11-18": 3741.9, "2026-11-19": 3685.5}})
    d["open"] = {"brent": "2026-11-19"}
    html = fd._macro_data_view(d)
    assert "90.05 美元/桶" in html
    assert html.count('class="mdopen"') == 1                # 只有布蘭特；黃金已結算不標
    d["open"] = {"brent": "2026-11-18"}                     # 標記不是最新一天＝已過期，不標
    assert 'class="mdopen"' not in fd._macro_data_view(d)


# 2026-11-26～11-30 布蘭特實際落檔：Yahoo 連續價格在 1 月、2 月兩個合約之間跳（路透 11/26 結算 96.57、+1.96）
_ROLL_BRENT = {"2026-11-23": 89.37, "2026-11-24": 91.4, "2026-11-25": 94.61, "2026-11-26": 91.73,
               "2026-11-27": 95.44, "2026-11-29": 90.63, "2026-11-30": 95.66, "2026-12-01": 94.79,
               "2026-12-02": 95.33, "2026-12-03": 92.94}


def test_roll_windows_follow_exchange_expiry():
    """換月期間＝到期日前幾個平日到到期日（2026-12-09 使用者回「好」；布蘭特 2026-12-24 由 3 個放寬到 6 個）：布蘭特每月最後一個營業日、
    黃金 1、3、5、7、9、11 月底（偶數月合約的第一通知日）；其他指標不換月。"""
    from datetime import date
    from arm import macrochips as mc
    assert mc.roll_windows("brent", date(2026, 11, 20), date(2026, 12, 31)) == [
        (date(2026, 11, 20), date(2026, 11, 30)), (date(2026, 12, 23), date(2026, 12, 31))]
    assert mc.roll_dirty("brent", "2026-12-22", "2026-12-23") and not mc.roll_dirty("brent", "2026-12-21", "2026-12-22")   # 93.90 → 88.25 是換合約
    assert mc.roll_windows("gold", date(2026, 11, 1), date(2027, 2, 10)) == [
        (date(2026, 11, 25), date(2026, 11, 30)), (date(2027, 1, 26), date(2027, 1, 29))]
    assert mc.roll_windows("gold", date(2026, 12, 1), date(2026, 12, 31)) == []   # 12 月底黃金不換
    assert mc.roll_windows("vix", date(2026, 11, 1), date(2026, 12, 31)) == []
    assert mc._last_weekday(2027, 1) == date(2027, 1, 29) and mc._last_weekday(2026, 10) == date(2026, 10, 30)


def test_roll_dirty_blanks_changes_around_expiry():
    """比較的兩天碰到換月期間（或跨過它）漲跌就不算；到期後第 1 個交易日也不算、第 2 個起照算。"""
    from arm import macrochips as mc
    ks = sorted(_ROLL_BRENT)
    dirty = [b for a, b in zip(ks, ks[1:]) if mc.roll_dirty("brent", a, b)]
    assert dirty == ["2026-11-24", "2026-11-25", "2026-11-26", "2026-11-27", "2026-11-29", "2026-11-30", "2026-12-01"]
    assert not mc.roll_dirty("vix", "2026-11-26", "2026-11-27")
    assert mc.roll_dirty("brent", "2026-11-20", "2026-12-02")              # 跨過整個換月期間也不算
    doc = {"series": {"brent": {k: v for k, v in _ROLL_BRENT.items() if k <= "2026-11-26"}}}
    assert mc.rolling(doc, "brent") and mc.day_change(doc, "brent") is None and mc.change_n(doc, "brent", 2) is None
    doc = {"series": {"brent": _ROLL_BRENT}}
    assert not mc.rolling(doc, "brent") and mc.day_change(doc, "brent") == -2.39
    assert mc.change_n(doc, "brent", 1) == -2.39 and mc.change_n(doc, "brent", 5) is None   # 近 5 日跨過換月


def test_thermometer_and_print_show_roll_not_change():
    """溫度計與列印版：換月中的日漲跌寫灰字「換月中」，不寫數字。"""
    from arm import printview
    d = _doc({"brent": {k: v for k, v in _ROLL_BRENT.items() if k <= "2026-11-26"},
              "gold": {"2026-12-01": 3627.7, "2026-12-02": 3679.5}})
    html = fd._macro_data_view(d)
    assert html.count('class="mdroll"') == 1 and ">-2.88<" not in html
    assert ".mdroll{" in fd._CSS
    assert "換月中" in printview._lvl_row(d, "brent", "布蘭特原油", "level", 2, "美元/桶")
    assert "換月中" not in printview._lvl_row(d, "gold", "黃金期貨", "level", 1, "美元/盎司")


# 2026-12 實際抓到的三張布蘭特合約（Yahoo）；媒體報的近月結算：12/22 93.90、12/23 90.65、12/24 90.80
_BZ = {"BZG27.NYM": {"2026-12-21": 90.61, "2026-12-22": 93.9, "2026-12-23": 90.65, "2026-12-24": 90.8, "2026-12-28": 90.22},
       "BZH27.NYM": {"2026-12-21": 88.59, "2026-12-22": 91.34, "2026-12-23": 88.45, "2026-12-24": 88.22, "2026-12-28": 88.07},
       "BZ=F": {"2026-12-21": 90.61, "2026-12-22": 93.9, "2026-12-23": 90.65, "2026-12-24": 90.8, "2026-12-28": 88.07}}


def _fetch_with(monkeypatch, bars, day, prev=None):
    from datetime import date, datetime
    from arm import macrochips as mc
    monkeypatch.setattr(mc, "_yahoo_series", lambda sym, norm=None, close_only=False: dict(bars.get(sym, {})))
    monkeypatch.setattr(mc, "_twse_inst_all", lambda d, diag=None: (None, "x"))
    monkeypatch.setattr(mc, "_twse_margin", lambda d: None)
    monkeypatch.setattr(mc, "_taifex_tx_foreign", lambda *a, **k: {})
    monkeypatch.setattr(mc, "_taifex_pc_ratio", lambda *a, **k: {})
    monkeypatch.setattr(mc.clock, "today_tw", lambda: date.fromisoformat(day))
    monkeypatch.setattr(mc.clock, "now_tw", lambda: datetime.fromisoformat(day + "T06:00"))
    monkeypatch.setattr(mc, "load", lambda: prev or {"series": {}})
    return mc.fetch()


def test_brent_front_contract_calendar():
    from datetime import date
    from arm import macrochips as mc
    name = lambda d: (lambda n: f"{mc._MONTH_CODE[n % 12]}{n // 12 % 100}")(mc._front_month(d))
    assert mc._brent_expiry(2026, 12) == date(2026, 12, 30) and mc._brent_expiry(2026, 11) == date(2026, 11, 30)
    assert [name(date(2026, 11, 30)), name(date(2026, 12, 1)), name(date(2026, 12, 30)), name(date(2026, 12, 31)),
            name(date(2027, 1, 29)), name(date(2027, 2, 1))] == ["F27", "G27", "G27", "H27", "H27", "J27"]


def test_brent_uses_the_contract_everyone_quotes(monkeypatch):
    """2026-12-29：連續價格已經換成 3 月合約（88.07），媒體報的是 2 月合約（結算 90.15）→ 抓 2 月合約、漲跌照算、不寫「換月中」。"""
    from datetime import date
    from arm import macrochips as mc, usnews
    doc = _fetch_with(monkeypatch, _BZ, "2026-12-29")
    assert doc["series"]["brent"]["2026-12-28"] == 90.22 and doc["ct"]["brent"]["2026-12-28"] == ["BZG27", 90.8]
    assert not mc.rolling(doc, "brent") and mc.day_change(doc, "brent") == -0.58 and mc.change_n(doc, "brent", 3) == -3.68
    html = fd._macro_data_view(doc)
    assert "90.22 美元/桶" in html and 'class="mdroll"' not in html and 'class="mdopen"' in html
    f = usnews.market_flags(date(2026, 12, 29), chips=doc)["brent"]
    assert not f.get("roll") and f["open"] and "-0.64%" in f["disp"] and "結算 90.80" in f["disp"]


def test_brent_roll_day_compares_the_same_contract(monkeypatch):
    """2 月合約 12/30 到期，12/31 換 3 月合約：價格從 91 變 89，漲跌要和 3 月合約自己的前一天比；近 5 日跨過換約就不寫。"""
    from arm import macrochips as mc
    g = {**_BZ["BZG27.NYM"], "2026-12-29": 90.5, "2026-12-30": 91.0}
    h = {**_BZ["BZH27.NYM"], "2026-12-29": 88.3, "2026-12-30": 88.6, "2026-12-31": 89.1}
    doc = _fetch_with(monkeypatch, {"BZG27.NYM": g, "BZH27.NYM": h, "BZ=F": h}, "2027-01-01")
    assert doc["series"]["brent"]["2026-12-30"] == 91.0 and doc["ct"]["brent"]["2026-12-31"] == ["BZH27", 88.6]
    assert mc.day_change(doc, "brent") == 0.5 and not mc.rolling(doc, "brent") and mc.change_n(doc, "brent", 5) is None
    # 2 月合約到期後 Yahoo 拿掉：之前存的 2 月價格要留著，不能被 3 月合約或連續價格蓋掉
    h2 = {**h, "2027-01-04": 90.0}
    d2 = _fetch_with(monkeypatch, {"BZH27.NYM": h2, "BZ=F": h2}, "2027-01-05", prev=doc)
    assert d2["series"]["brent"]["2026-12-30"] == 91.0 and mc.day_change(d2, "brent") == 0.9
    assert d2["ct"]["brent"]["2026-12-28"][0] == "BZG27"


def test_brent_falls_back_when_contracts_are_missing(monkeypatch):
    """單一合約抓不到：新的一天用連續價格、照舊寫「換月中」；已經存好的單一合約價格不被蓋掉。"""
    from arm import macrochips as mc
    doc = _fetch_with(monkeypatch, _BZ, "2026-12-29")
    cont = {**_BZ["BZ=F"], "2026-12-29": 88.4}
    d2 = _fetch_with(monkeypatch, {"BZ=F": cont}, "2026-12-30", prev=doc)
    assert d2["series"]["brent"]["2026-12-28"] == 90.22 and d2["series"]["brent"]["2026-12-29"] == 88.4
    assert mc.rolling(d2, "brent") and mc.day_change(d2, "brent") is None

