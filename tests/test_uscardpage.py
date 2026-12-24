"""美股個股卡（arm/lab/uscardpage.py；配置頁 v2 第 4 步，docs/lab_cfg_v2_plan.md 第 3.3 節）：
配置頁美股列點了打開的卡片——配置、為什麼選它、走勢、分析師、公司；網址 #us=代號。"""
import json
import re
import shutil
import subprocess

import pytest

from arm.lab import cfgpage as CF
from arm.lab import corepage as CPG
from arm.lab import page
from arm.lab import uscardpage as UCP
from arm.lab import ussxspec as QX
from test_cfgpage import QMX, R, _bundle, _data, _h, _qm  # noqa: F401 —— fixture 共用
from test_corepage import BANNED, JARGON, NOT_PLAIN, _text

METHOD = ("只當參考", "看不出", "樣本", "亂排", "打亂", "預估之後", "判定", "對照", "規格", "門檻", "區間", "研究", "注意", "隨便挑一天")


def _card(codes, cal=("2026-10-21", "2026-10-22", "2026-10-23"), an=None, px=None):
    """假的 ussx_card.json：每檔三天收盤與 50 日線（px＝{代號: 最後一天收盤}）。"""
    s = {}
    for k, c in enumerate(codes):
        base = (px or {}).get(c, 102.0 + 10 * k) / 1.02
        s[c] = {"c": [base, base * 1.01, base * 1.02], "m": [None, base * 0.95, base * 0.96], "at": cal[-1],
                "an": (an or {}).get(c), "an_at": cal[-1]}
    return {"ver": 1, "d": cal[-1], "cal": list(cal), "codes": list(codes), "s": s}


def _has(h: str, s: str) -> bool:
    """HTML 看得到的字裡有沒有 s（標籤換成空白會多出空格，比較時不看空白）。"""
    return re.sub(r"\s+", "", s) in re.sub(r"\s+", "", _text(h))


def _qmc(QMX, card, **kw):
    q = _qm(QMX, **kw)
    q["C"] = card
    return q


def test_five_rows_follow_rule_and_format():
    q = QX.QM
    rows = UCP.five_rows()
    assert [k for k, _, _ in rows] == ["rs", "d52h", "om", "roe", "cap"]            # 同 ussxqm.KEYS 的順序
    assert rows[0][2] == f"要 {q['rs']:.0f} 以上" and rows[1][2] == f"要在 {-q['d52h'] * 100:.0f}% 以內"
    assert rows[4][2] == "要 20 億美元以上"
    assert UCP.five_txt("d52h", -0.0915) == "低 9.2%" and UCP.five_txt("d52h", 0.0) == "在高點"
    assert UCP.five_txt("cap", 1.207e11) == "1,207 億" and UCP.five_txt("cap", 2.261e9) == "22.6 億"
    assert UCP.five_txt("rs", 97.6) == "98" and UCP.five_txt("om", 0.1168) == "11.7%" and UCP.five_txt("roe", None) == "—"
    assert UCP.five_ok("rs", 79.0) is False and UCP.five_ok("d52h", -0.25) is True and UCP.five_ok("cap", None) is None


def test_build_order_sections_and_numbers(R, QMX, monkeypatch):
    """順序＝持有中、待買進、名單前幾名（手上沒有的）；每一檔三段 HTML（配置、為什麼選它、公司）＋走勢與分析師的資料。
    持有中的「占全部資金」和配置頁那一列一樣（us_state）。"""
    monkeypatch.setattr(CPG, "qm_on", lambda mk, q: True)
    monkeypatch.setattr(CPG, "_US_INTRO", {"VLO": "美國瓦萊羅能源（Valero Energy），大型煉油商；在美國…"})
    lst = [{"c": c, "rs": 99.0 - i} for i, c in enumerate(["VLO", "F", "P1", "P2"])]
    card = _card(["VLO", "F", "P1"], px={"VLO": 419.28})
    qm = _qmc(QMX, card, hold=[_h("VLO", 0.5, ent="2026-08-31", r=0.165, px=419.26, ma=392.41)], buy=["F"], idle=0.5,
              lst=lst, d="2026-10-23", nxt="2026-10-26")
    qm["L"]["now"]["met"] = {"VLO": [98.0, -0.0915, 0.1168, 0.2939, 1.207e11], "F": [97.0, -0.08, 0.33, 1.17, 1.3e11],
                             "P1": [96.0, -0.3, 0.05, 0.2, 1.5e9]}
    qm["L"]["now"]["met0"] = {"VLO": {"wk": "2026-08-28", "v": [96.0, -0.0017, 0.1168, 0.2939, 1.0146e11]}}
    X = CF.us_parts(_data(), _bundle(R, qm=qm))
    uc = X["uc"]
    assert uc["o"] == ["VLO", "F", "P1", "P2"] and uc["cal"] == card["cal"]
    G = CF.us_state(_bundle(R, qm=qm))
    v = uc["s"]["VLO"]
    assert v["nm"] == "瓦萊羅能源" and v["what"] == "大型煉油商" and v["px"] == card["s"]["VLO"]["c"][-1]
    st = _text(v["st"])
    assert f"占這條策略的錢 {CPG._wp(G['rows'][0]['w'])}" in st and _has(v["st"], "8/31（一）買進 359.88（回測），現在 419.28（+16.5%）")
    assert "上線以來" not in st                                  # 沒有開始照做那一週的紀錄：不寫上線以來
    assert "收盤跌破 50 日線，就在下一個交易日開盤賣" in st and "50 日線現在" in st
    assert v["ent"] == ["2026-08-31", pytest.approx(419.26 / 1.165)] and v["out"] is None
    w = v["why"]
    assert "買進時" in w and "8/28 那週" in w and "10/23 那週" in w and w.count('class="ucok"') == 10   # 兩欄、五個都過
    assert "10/23 那週的名單第 1 名（共 4 檔）" in _text(w)
    assert "營業利益增加的比營收增加的多" in _text(w) and "那一季不算" in _text(w)          # ussxspec VER 7：一次性收入
    f = uc["s"]["F"]
    assert "待買進" in _text(f["st"]) and "10/26（一）開盤買" in _text(f["st"]) and "買進時" not in f["why"]
    p1 = uc["s"]["P1"]
    assert "手上沒有：10/23 那週名單第 3 名" in _text(p1["st"]) and p1["why"].count('class="ucno"') == 3   # 離高點、營益率、市值沒過
    p2 = uc["s"]["P2"]
    assert "c" not in p2 and "這週的五個數字還沒有" in _text(p2["why"])                    # 沒有卡片資料、沒有五個數字
    assert "Yahoo Finance" in v["co"] and "https://www.sec.gov/cgi-bin/browse-edgar?" in v["co"] and "CIK=VLO" in v["co"]
    for c, x in uc["s"].items():
        t = _text(x["st"] + x["why"] + x["co"])
        for wd in BANNED + JARGON + NOT_PLAIN + METHOD:
            assert wd not in t, (c, wd)


def test_rows_open_card_and_fall_back_to_yahoo(R, QMX, monkeypatch):
    """配置頁美股：持股列、名單、接下來的買賣裡的股票名都開卡片（#us=代號）；卡片沒有那一檔才開 Yahoo Finance。"""
    monkeypatch.setattr(CPG, "qm_on", lambda mk, q: True)
    lst = [{"c": "A", "rs": 99.0}, {"c": "F", "rs": 97.0}, {"c": "Q", "rs": 96.0}]
    qm = _qmc(QMX, _card(["A", "F"]), hold=[_h("A", 0.5)], buy=["F"], idle=0.5, lst=lst)
    X = CF.us_parts(_data(), _bundle(R, qm=qm))
    h, s = X["hold"], X["sched"]
    assert '<a class="cfrow" href="#us=A" data-us="A">' in h and '<a class="cfrow todo" href="#us=F" data-us="F">' in h
    assert 'href="#us=Q" data-us="Q"' in h                                                 # 名單前幾名也開卡片
    assert 'data-us="F"' in s and "點股票看個股卡" in _text(s) and "點股票看走勢、為什麼選它、分析師預估" in _text(h)
    G = {"uc": {"A"}, "nms": {}}
    assert CF._ua("A", G) == 'href="#us=A" data-us="A"' and CF._ua("Z", G) == CF._yf("Z")
    monkeypatch.setattr(CPG, "qm_on", lambda mk, q: False)                               # 強勢品質股沒在用：沒有卡片
    X = CF.us_parts(_data(), _bundle(R, qm=None))
    assert X["uc"] is None and "data-us" not in X["hold"]


def test_cfg_line_variants(R, QMX, monkeypatch):
    """配置段：已經跌破 50 日線（哪天開盤賣）、這週賣掉了、警訊放現金中。"""
    monkeypatch.setattr(CPG, "qm_on", lambda mk, q: True)
    W = {"base": "2026-10-22", "d": "2026-10-23", "hold": [{"c": "A", "px": 100.0, "pct": 0.05, "ma": 95.2},
                                                           {"c": "B", "px": 50.0, "pct": -0.02, "ma": 51.0}],
         "sell": [{"c": "B", "trig": "2026-10-23", "on": "2026-10-26"}]}
    qm = _qmc(QMX, _card(["A", "B"]), hold=[_h("A", 0.5), _h("B", 0.25, px=50.0)], idle=0.25, d="2026-10-22", nxt="2026-10-23", W=W)
    uc = CF.us_parts(_data(), _bundle(R, qm=qm))["uc"]
    assert _has(uc["s"]["B"]["st"], "10/26（一）開盤賣（10/23 收盤跌破 50 日線）") and uc["s"]["B"]["out"] == "2026-10-26"
    assert _has(uc["s"]["A"]["st"], "50 日線現在 95.20（收盤比它高 5.0%）")
    from test_corepage import _us
    N = _us()
    N.update(now=0.0, next=0.0, due=False, on=False, ok=False)
    uc = CF.us_parts(_data(), _bundle(R, qm=qm, spx=N))["uc"]
    assert "警訊：全部持股放現金中" in _text(uc["s"]["A"]["st"])
    W2 = {"base": "2026-10-23", "d": "2026-10-27", "hold": [{"c": "A", "px": 110.0, "pct": 0.05}],
          "sell": [{"c": "B", "trig": "2026-10-26", "on": "2026-10-27"}]}
    qm = _qmc(QMX, _card(["A", "B"]), hold=[_h("A", 0.45), _h("B", 0.45, px=50.0)], idle=0.1, W=W2)
    uc = CF.us_parts(_data(), _bundle(R, qm=qm))["uc"]
    assert _has(uc["s"]["B"]["st"], "10/27（二）開盤賣掉了（10/26 收盤跌破 50 日線）")
    assert uc["o"][:2] == ["A", "B"] and uc["s"]["B"]["ent"][0] == "2026-08-03"


def test_target_price_only_in_analyst_function():
    """「目標價」只准出現在分析師那一支（ucAn：引述 Yahoo 的分析師數字、附來源連結；同台股公司卡法人預估的例外）。"""
    js = UCP.JS
    i = js.index("function ucAn(")
    j = js.find("\nfunction ", i + 1)
    j = js.find("\n/*", i + 1) if j < 0 else min(j, js.find("\n/*", i + 1))
    body = js[i:j]
    assert "目標價" in body and "/analysis/" in body and "Yahoo Finance" in body
    assert "目標價" not in js.replace(body, "") + UCP.CSS
    src = open(UCP.__file__, encoding="utf-8").read().replace(js, "")
    assert "目標價" not in src.replace("「目標價」只准出現在 ucAn", "")
    for w in BANNED:
        if w != "目標價":
            assert w not in js + UCP.CSS, w


NODE = shutil.which("node")


def _run_an(S, last="2026-10-23"):
    js = UCP.JS
    i = js.index("function ucMd(")
    fns = "".join(js[js.index(f"function {n}("):js.index("\n", js.index(f"function {n}("))] + "\n" for n in ("ucMd", "ucPx", "ucNg", "ucDt", "ucCal", "ucCu", "ucSg", "ucCmp")) + js[js.index("const UCUR="):js.index("\n", js.index("const UCUR="))]
    k = js.index("function ucAn(")
    an = js[k:js.index("\n/*", k)]
    prog = r"""
function f(x,d=1){if(x==null)return '—';return Number(x).toLocaleString('en-US',{minimumFractionDigits:d,maximumFractionDigits:d});}
function sgn(x,d=1,suf=''){if(x==null)return '—';const c=x>0?'up':x<0?'dn':'mu';return `<span class=${c}>${x>0?'+':''}${f(x,d)}${suf}</span>`;}
function esc(s){return String(s??'');}
function mdw(d){return d?`${+d.slice(5,7)}/${+d.slice(8,10)}（W）`:'—';}
const UCD={cal:['2026-10-22',%s]};
%s
%s
process.stdout.write(ucAn('VLO',%s));
""" % (json.dumps(last), fns, an, json.dumps(S))
    del i
    r = subprocess.run([NODE, "-e", prog], capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr
    return re.sub(r"<[^>]+>", "", r.stdout)


@pytest.mark.skipif(not NODE, reason="沒有 node")
def test_analyst_text_cases():
    a = {"n": 19, "tp": [423.53, 435.0, 530.0, 238.0], "rc": [3, 6, 8, 3, 0], "ed": ["2026-10-22"], "ede": False,
         "y0": {"end": "2026-12-31", "e": [59.644, 15, 10.61], "t90": 35.237, "r": [1622.5, 1226.9]},
         "y1": {"end": "2027-12-31", "e": [51.652, 18, 59.644], "t90": 24.885, "r": [1444.9, 1622.5]}}
    t = _run_an({"px": 419.28, "an": a, "an_at": "2026-10-23"})
    assert "2026 年 EPS 預估 59.64（15 位；90 天前 35.24，上修；比去年 +462%）" in t
    assert "2027 年 EPS 預估 51.65（18 位；90 天前 24.89，上修；比前一年 −13%）" in t
    assert "營收預估 1,623 億美元（比去年 +32%）" in t
    assert "目標價 435.00，比現價高 3.7%（19 位分析師的中位數）最高 530.00、最低 238.00" in t
    assert "評等：強力看好 3、看好 6、中立 8、看淡 3" in t and "強力看淡" not in t
    assert "上次財報 10/22（W）（下次的日期還沒公布）" in t                                   # Yahoo 還沒換成下一次
    b = dict(a, ed=["2026-11-24", "2026-11-28"], ede=True, tp=[50.0, None, 60.0, 40.0])
    b["y0"] = {"end": "2027-01-31", "e": [-0.5, 4, -1.2], "t90": -0.5, "r": [21.9, 20.0]}
    t = _run_an({"px": 55.0, "an": b})
    assert "下次財報 11/24～11/28（公司還沒公布，Yahoo 估的日期）" in t
    assert "到 2027 年 1 月的年度 EPS 預估 −0.50（4 位；和 90 天前差不多；虧損縮小）" in t
    assert "目標價 50.00，比現價低 9.1%（19 位分析師的平均）" in t and "營收預估 21.9 億美元" in t
    assert "分析師資料還沒有" in _run_an({"px": 1.0, "an": None})


def test_page_wiring():
    """頁面：uscardpage 的 JS 在 cfgpage 後面（要用 CFG）、copage 前面、頁面初始化之前；#us= 的網址、關閉、左右鍵。"""
    html = page.render({"rows": [], "asof": {}})
    js = html[html.index("<script>"):]
    i_cf, i_uc, i_co, i_init = js.index("const CFG=D.cfg||{}"), js.index("const UCD="), js.index("/* ---- 查公司"), js.index("go(v,at);")
    assert i_cf < i_uc < i_co < i_init and UCP.CSS in html
    assert "/^#(s|co|us)=/.test(location.hash)" in page._JS                                 # 換分頁時保留 #us=
    assert "/^#us=/.test(location.hash)?'us':'tw'" in page._JS                              # 直接打開 #us= 到配置・美股
    assert "PUSHED&&/^#(s|us)=/.test(location.hash)" in page._JS and "ucStep(d)" in page._JS
    assert "{const m=location.hash.match(/^#us=(.+)$/);if(m)ucRender(decodeURIComponent(m[1]));}" in page._JS
    for s in ("data-us", "#us=", "function ucRender(", "function ucSvg(", "id=uc-st", "id=uc-why", "id=uc-px", "id=uc-an", "id=uc-co",
              "id=uc-gr", "id=uc-pf", "id=uc-val", "data-ucrg", "id=uc-sx", "id=uc-ind", "id=uc-ch"):
        assert s in UCP.JS, s
    for col in set(re.findall(r"#[0-9a-f]{6}\b", UCP.JS)):                                      # 深色模式換色（page.THEME_HEX）
        assert col in page.THEME_HEX, col
    if NODE:
        r = subprocess.run([NODE, "--check", "-"], input=UCP.JS, capture_output=True, text=True, timeout=60)
        assert r.returncode == 0, r.stderr


def test_core_data_carries_card(monkeypatch):
    """配置頁的卡片資料從 sigpage.core_data 的 qm["C"] 來（uscard.load）。"""
    from arm.lab import sigpage
    src = open(sigpage.__file__, encoding="utf-8").read()
    assert '"C": UC.load()' in src and '"F": UF.load()' in src


def test_us_card_writes_return_since_live_start(R, QMX, monkeypatch):
    """檢討第 1 步：開始照做（QM_LIVE 10/23）以前照規則買的標「回測」，另寫上線以來＝10/23 收盤到卡片上最新的收盤。"""
    monkeypatch.setattr(CPG, "qm_on", lambda mk, q: True)
    card = _card(["VLO"], px={"VLO": 430.0})
    qm = _qmc(QMX, card, hold=[_h("VLO", 0.5, ent="2026-08-31", r=0.165, px=419.26, ma=392.41)], idle=0.5,
              lst=[{"c": "VLO", "rs": 99.0}], d="2026-10-23", nxt="2026-10-26")
    qm["L"]["weeks"] = {"2026-10-23": {"hold": [{"c": "VLO", "px": 400.0}]}}
    v = CF.us_parts(_data(), _bundle(R, qm=qm))["uc"]["s"]["VLO"]
    assert _has(v["st"], "8/31（一）買進 359.88（回測），現在 430.00（+19.5%）；上線以來（10/23 收盤起）+7.5%")


# ── 走勢 5 年、成長、獲利、估值（docs/lab_review_plan.md 第 4 節 (a)(b)(c)） ─────────────────────────

def _wd(a, b):
    from datetime import date, timedelta
    d, out = date.fromisoformat(a), []
    while d <= date.fromisoformat(b):
        if d.weekday() < 5:
            out.append(d.isoformat())
        d += timedelta(days=1)
    return out


def test_weekly_px_merges_boundary_week():
    cal = _wd("2025-10-28", "2026-10-23")                                        # 2025-10-28 是週二
    rec = {"c": [100.0 + i for i in range(len(cal))], "wk": [["2025-10-17", 90.0, 10], ["2025-10-27", 95.0, 3]]}
    w = UCP.weekly_px(rec, cal)
    assert w[0] == ("2025-10-17", 90.0) and w[1] == ("2025-10-31", 103.0)        # 10/27（一）那週併進近一年的那幾天
    assert len({UCP._monday(d) for d, _ in w}) == len(w) and w[-1] == (cal[-1], 100.0 + len(cal) - 1)


def _fin(eps=(1.0, 1.0, 1.0, 1.0, 2.0, 2.0, 2.0, 2.0), filed_lag=40, y0=2024):
    """len(eps) 季（y0 年第一季起）：營收 100、110…、EPS 照給的、股東權益 1000、流通股數 100 百萬股。"""
    from datetime import date, timedelta
    ends = [f"{y0 + i // 4}-{('03-31', '06-30', '09-30', '12-31')[i % 4]}" for i in range(len(eps))]
    q = []
    for i, e in enumerate(ends):
        fd = (date.fromisoformat(e) + timedelta(days=filed_lag)).isoformat()
        rev = 100.0 + 10 * i
        q.append([e, fd, rev, rev * 0.5, rev * 0.2, rev * 0.1, eps[i], 1000.0])
    return {"q": q, "sh": [["2024-04-30", "2024-05-10", 100.0], ["2025-10-30", "2026-02-09", 100.0]]}


def test_growth_rows_yoy_margins_roe():
    g = UCP.growth_rows(_fin())
    last = g[-1]
    assert last[0] == "2025-12-31" and last[2] == 1.7                           # 營收 170 百萬＝1.7 億美元
    assert last[3] == pytest.approx(170 / 130 - 1, abs=1e-4) and last[8] == pytest.approx(1.0)   # 年增；EPS 2 比 1
    assert last[4] == 0.5 and last[5] == 0.2 and last[6] == 0.1
    assert last[9] == pytest.approx((14 + 15 + 16 + 17) / 1000, abs=1e-4)      # 近四季淨利 ÷ 股東權益
    assert g[0][3] is None and g[3][9] is None                                  # 第一年沒有去年同一季；不到五季沒有期初
    f = _fin()
    f["q"][3][6] = -1.0
    assert UCP.growth_rows(f)[-1][8] is None                                    # 去年同一季虧損：EPS 年增不算


def test_valuation_split_and_own_history(monkeypatch):
    """分割以前公布的 EPS、股數換算成分割後（股價本來就是分割還原的）；本益比和自己近 5 年每週比。"""
    monkeypatch.setattr(UCP.UF, "FRESH_D", 400)                                   # 假資料的最近一季是 2025-12-31；停住的另外測
    cal = _wd("2025-10-28", "2026-10-23")
    old = [[d, 50.0, 1000] for d in _wd("2021-10-25", "2025-10-24") if d.endswith(("-03", "-10", "-17", "-24"))]
    rec = {"c": [60.0] * len(cal), "wk": old, "spl": [["2025-03-01", 2.0]],
           "div": [["2020-06-01", 9.0], ["2024-06-03", 0.5], ["2025-06-02", 0.5], ["2026-06-01", 0.6]]}
    f = _fin(eps=(2.0,) * 16 + (1.0,) * 4, y0=2021)                              # 2024 年以前的 EPS 是分割以前公布的（2 → 1）
    v = UCP.valuation(f, rec, cal, 60.0)
    assert v["ttm"] == pytest.approx(4.0) and v["pe"] == 15.0
    assert v["bvps"] == pytest.approx(1000 / 100) and v["pb"] == 6.0           # 2026-02 公布的股數已經是分割後
    assert v["cap"] == pytest.approx(60 * 100 / 100)                             # 億美元
    assert v["yld"] == pytest.approx(0.6 / 60) and v["ndiv"] == 1
    yrs = dict(v["dy"])
    assert "2021" not in yrs and yrs["2022"] == 0.0 and yrs["2024"] == 0.5 and yrs["2026"] == 0.6 and v["dym"] == 10
    ph = v.get("peh")
    assert ph and ph["n"] >= UCP.PE_MIN_N and ph["from"].startswith("2021")
    # 舊的那幾週：股價 50 ÷（四季 EPS 2×4 ÷ 2）＝ 12.5 倍，沒有換算會變 6.25
    assert ph["lo"] == pytest.approx(12.5) and 0 <= ph["pct"] <= 100
    v0 = UCP.valuation(f, {"c": [60.0] * len(cal)}, cal, 60.0)
    assert v0.get("short") and "peh" not in v0                                  # 只有近一年的股價：還不和自己比
    assert UCP.fin_view(None, rec, cal, 60.0, None, {}) is None


@pytest.mark.skipif(not NODE, reason="沒有 node")
def test_js_series_weekly_matches_python():
    """瀏覽器端的 3 年、5 年每週點＝Python 的 weekly_px（同一週併成一點，成交量加總）；6 個月、1 年是每天。"""
    cal = _wd("2025-10-28", "2026-10-23")
    old = [[d, 50.0 + i, 7] for i, d in enumerate(d for d in _wd("2021-10-25", "2025-10-27") if d.endswith(("-03", "-10", "-17", "-24", "-27")))]
    S = {"c": [100.0 + i for i in range(len(cal))], "m": [None] * len(cal), "v": [5] * len(cal), "wk": old}
    js = UCP.JS
    names = ("ucCal", "ucDay", "ucIso", "ucMon", "ucSeries")
    fns = ""
    for n in names:
        i = js.index(f"function {n}(")
        j = js.find("\nfunction ", i + 1)
        fns += js[i:j] + "\n"
    k = js.index("const UCRGS=")
    prog = js[k:js.index("\n", k)] + "\n" + fns + "const UCD={cal:%s};\nconst S=%s;\n" % (json.dumps(cal), json.dumps(S)) + \
        "process.stdout.write(JSON.stringify({y:ucSeries(S,'1y'),f:ucSeries(S,'5y'),h:ucSeries(S,'6m')}));"
    r = subprocess.run([NODE, "-e", prog], capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr
    o = json.loads(r.stdout)
    assert not o["y"]["wk"] and len(o["y"]["d"]) == len(cal) and o["h"]["d"][0] > "2026-04-20"
    py = UCP.weekly_px({"c": S["c"], "wk": old}, cal)
    first = o["f"]["d"][0]
    assert list(zip(o["f"]["d"], o["f"]["c"])) == [x for x in py if x[0] >= first]
    i = o["f"]["d"].index("2025-10-31")                                         # 跨過近一年起點的那週：舊的 7 千股＋四天各 5 千股
    assert o["f"]["v"][i] == 7 + 5 * 4 and o["f"]["m"][i] is None


# ── 籌碼、同產業、飆股檢查（docs/lab_review_plan.md 第 4 節 (d)(e)(f)） ─────────────────────────

def test_tx_text_and_chips():
    assert UCP.tx_text("Sale at price 80.10 - 82.00 per share.") == "賣出，每股 80.10～82.00"
    assert UCP.tx_text("Purchase at price 12.5 per share.") == "買進，每股 12.5"
    assert UCP.tx_text("Conversion of Exercise of derivative security at price 0.00 per share.") == "執行選擇權"
    assert UCP.tx_text("Stock Award(Grant) at price 0.00 per share.") == "公司給股"
    assert UCP.tx_text("Stock Gift at price 0.00 per share.") == "贈與"
    assert UCP.tx_text("") == "（沒有說明）" and UCP.tx_text("Something else") == "Something else"
    a = {"sh": [0.02, 2.4, 1.5e7, 1.2e7, "2026-09-30"], "mh": [0.18, 0.717, 1432.0],
         "tx": [["2026-10-01", "XIE KEN", "CEO", "Sale at price 80.10 per share.", 5e4, 4e6]] * 10}
    c = UCP.chips(a)
    assert c["sh"] == a["sh"] and c["mh"] == a["mh"] and "ns" not in c
    assert len(c["tx"]) == 8 and c["tx"][0][3] == "賣出，每股 80.10"
    assert UCP.chips(None) is None and UCP.chips({"n": 3}) is None


def _sx_rows(eps_yoy, rev_yoy, gm, roe=0.2):
    """growth_rows 形狀的 12 季（只填飆股檢查會看的欄）：EPS 年增、營收年增、毛利率依序給最近 3 季（舊到新）。"""
    ends = [f"{2024 + i // 4}-{('03-31', '06-30', '09-30', '12-31')[i % 4]}" for i in range(12)]
    g = [[e, e, 1.0, 0.1, 0.4, 0.2, 0.1, 1.0, 0.1, roe] for e in ends]
    for k in range(3):
        g[9 + k][8], g[9 + k][3], g[9 + k][4] = eps_yoy[k], rev_yoy[k], gm[k]
        g[9 + k][2] = 1.0 + rev_yoy[k]                                            # 營收和年增對得起來（對不起來＝去年重編過，利潤率不比）
    return g


def test_sx_check_conditions_and_trend_template():
    g = _sx_rows((0.3, 0.4, 0.6), (0.2, 0.25, 0.3), (0.40, 0.42, 0.45))
    cal = _wd("2025-10-27", "2026-10-23")
    cs = [50.0 + 0.2 * i for i in range(len(cal))]                                # 一路漲：多頭排列
    x = UCP.sx_check(g, {"c": cs, "m": [None] * len(cal), "hi": ["2026-10-23", cs[-1] * 1.02]}, cal, 92.0)
    ck = {r[0]: r[2] for r in x["ck"]}
    assert ck == {"ey25": True, "eacc": True, "ry25": True, "racc": True, "gmd": True, "c33": True, "roe15": True}
    assert len(x["tt"]) == 8 and all(r[1] is True for r in x["tt"])
    t = x["tech"]
    assert t["px"] == round(cs[-1], 2) and t["m50"] == round(sum(cs[-50:]) / 50, 2) and t["rs"] == 92.0
    assert t["hi"] == round(cs[-1] * 1.02, 2) and t["lo"] == round(min(cs[-252:]), 2)
    g2 = _sx_rows((0.6, 0.4, 0.1), (0.3, 0.2, 0.1), (0.45, 0.42, 0.40), roe=0.05)
    cs2 = list(reversed(cs))                                                        # 一路跌
    y = UCP.sx_check(g2, {"c": cs2, "m": [None] * len(cal)}, cal, None)
    ck2 = {r[0]: r[2] for r in y["ck"]}
    assert ck2["ey25"] is False and ck2["eacc"] is False and ck2["c33"] is False and ck2["roe15"] is False
    assert ck2["gmd"] is False                                                       # 毛利率 0.40 比去年同一季 0.4 沒有高
    tt = dict(y["tt"])
    assert tt["股價在 50 日線之上"] is False and tt["強度 70 以上"] is None
    z = UCP.sx_check(None, {"c": [], "m": []}, cal, None)
    assert all(r[2] is None for r in z["ck"]) and z["tt"] == [] and z["tech"] == {}


def _run_fn(name, S, extra=""):
    """用 node 跑卡片的一段（ucSx／ucInd／ucCh），回純文字。"""
    js = UCP.JS
    names = ("ucCal", "ucMd", "ucPx", "ucNg", "ucPc", "ucDt", "ucMark", name)
    fns = ""
    for n in names:
        i = js.index(f"function {n}(")
        j = js.find("\nfunction ", i + 1)
        k = js.find("\n/*", i + 1)
        j = min(x for x in (j, k) if x > 0)
        fns += js[i:j] + "\n"
    prog = r"""
function f(x,d=1){if(x==null)return '—';return Number(x).toLocaleString('en-US',{minimumFractionDigits:d,maximumFractionDigits:d});}
function sgn(x,d=1,suf=''){if(x==null)return '—';const c=x>0?'up':x<0?'dn':'mu';return `<span class=${c}>${x>0?'+':''}${f(x,d)}${suf}</span>`;}
function pctT(x,d=1){return x==null?'—':(x>0?'+':x<0?'−':'')+f(Math.abs(x),d)+'%';}
function esc(s){return String(s??'');}
function mdw(d){return d?`${+d.slice(5,7)}/${+d.slice(8,10)}（W）`:'—';}
function kp(lbl,g,val,sub,c=''){return `[${lbl}:${val}${sub?'／'+sub:''}]`;}
const UCD={cal:['2026-10-23']};
@FNS@
@EXTRA@
process.stdout.write(@NAME@(@ARGS@));
""".replace("@FNS@", fns).replace("@EXTRA@", extra).replace("@NAME@", name).replace("@ARGS@", S)
    r = subprocess.run([NODE, "-e", prog], capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", r.stdout)).replace("&amp;", "&")


@pytest.mark.skipif(not NODE, reason="沒有 node")
def test_sx_peer_chip_sections_text():
    g = _sx_rows((0.3, 0.4, 0.6), (0.2, 0.25, 0.3), (0.40, 0.42, 0.45))
    cal = _wd("2025-10-27", "2026-10-23")
    cs = [50.0 + 0.2 * i for i in range(len(cal))]
    sx = UCP.sx_check(g, {"c": cs, "m": [None] * len(cal)}, cal, 92.0)
    t = _run_fn("ucSx", json.dumps({"sx": sx}))
    assert "8 項裡符合 8 項" in t and "趨勢樣板 8 項都符合（8／8）" in t and "飆股體質檢查" in t and "技術面" not in t
    ta = _run_fn("ucTa", json.dumps({"sx": sx}))                     # 技術面和台股個股卡一樣放在走勢後面（2026-11-11）
    assert ta.split()[0] == "技術面" and "均線多頭排列" in ta and "52 週最低收盤" in ta and "強度 92" in ta
    assert "資料還沒有" in _run_fn("ucSx", "{}") and _run_fn("ucTa", "{}") == ""
    peer = {"ind": "Oil & Gas Refining & Marketing", "sec": "Energy", "n": 9, "rk": 2, "d": "2026-10-28",
            "nm": {"MPC": "Marathon Petroleum"},
            "rows": [["MPC", 1289.8, 0.5383, 0.092, 0.4792, 15.1, 1.3333], ["VLO", 1227.4, 0.488, 0.0718, 0.2939, 17.0, 1.4218],
                     ["PBF", 93.9, None, None, None, None, None]]}
    t = _run_fn("ucInd", "'VLO'," + json.dumps({"fin": {"peer": peer}}))
    assert "Oil & Gas Refining & Marketing" in t and "這個產業有 9 家，VLO 市值排第 2" in t
    assert "MPC Marathon Petroleum 1,290 +54% 9.2% 48% 15.1 +133%" in t and "PBF 93.9 — — — — —" in t
    assert "不在 S&P 500／400／600 裡" in _run_fn("ucInd", "'CDNA',{fin:{g:[]}}") and "每週六更新" in _run_fn("ucInd", "'X',{}")
    ch = UCP.chips({"sh": [0.0206, 2.4, 1.5e7, 1.2e7, "2026-09-30"], "mh": [0.18, 1.138, 1432.0],
                    "ns": ["6m", 12.0, 3.0e5, 30.0, 9.0e5, -6.0e5, -0.004],
                    "tx": [["2026-10-01", "XIE KEN", "CEO", "Sale at price 80.10 per share.", 5e4, 4.05e6]]})
    t = _run_fn("ucCh", json.dumps({"chip": ch}))
    assert "[做空占流通股:2.1%／回補要 2.4 天]" in t and "[做空股數:1,500 萬股／比上個月 +25%]" in t
    assert "[法人持股:113.8%／1,432 家]" in t and "法人持股超過 100%" in t and "做空資料到 2026/9/30" in t
    assert "取得 12 筆、30.0 萬股" in t and "賣出 30 筆、90.0 萬股；淨減少 60.0 萬股（內部人持股的 0.4%）" in t
    assert "XIE KEN CEO 賣出，每股 80.10 賣出，每股 80.10 50,000 405.0" in t                    # 手機那一份在名字下面、電腦那一份自成一欄
    assert "資料還沒有" in _run_fn("ucCh", "{}")


@pytest.mark.skipif(not NODE, reason="沒有 node")
def test_analyst_rating_changes_and_eps_history_text():
    a = {"n": 19, "tp": [423.53, 435.0, 530.0, 238.0],
         "ud": [["2026-10-20", "Morgan Stanley", "main", "Overweight", "Overweight", 200.0, 230.0],
                ["2026-09-02", "Citi", "up", "Neutral", "Buy", 150.0, 210.0],
                ["2026-08-01", "UBS", "init", "", "Buy", None, 220.0]],
         "eh": [["2026-03-31", 1.3, 1.2], ["2026-06-30", 1.5, 1.6]]}
    t = _run_an({"px": 419.28, "an": a})
    assert "10/20 Morgan Stanley：維持 Overweight，目標價 200.00 調到 230.00" in t
    assert "9/2 Citi：調升 Neutral 改成 Buy，目標價 150.00 調到 210.00" in t
    assert "8/1 UBS：首次給評等 Buy，目標價 220.00" in t
    assert "近 2 季 EPS：實際和預估" in t and "2026/6/301.501.60−6%2026/3/311.301.20+8%" in t


def test_valuation_does_not_use_stopped_quarters_or_share_counts():
    """最近一季、流通股數停在很久以前（公司換了申報項目、分好幾種股票）＝本益比、市值不拿舊的算；市值改用篩選器的，推到今天的股價。"""
    cal = _wd("2025-10-28", "2026-10-23")
    f = _fin(y0=2021)
    rec = {"c": [50.0] * (len(cal) - 5) + [60.0] * 5}
    v = UCP.valuation(f, rec, cal, 60.0)
    assert "pe" not in v and "cap" not in v and v["ttm"] is None
    f["cap"] = [100.0, cal[-10]]
    assert UCP.valuation(f, rec, cal, 60.0)["cap"] == 120.0                      # 那天 50、現在 60
    q = [[e, e, 100.0, None, None, 25.0, None, None] for e in ("2025-12-31", "2026-03-31", "2026-06-30", "2026-09-30")]
    v = UCP.valuation({"q": q, "cap": [100.0, cal[-1]]}, rec, cal, 60.0)
    assert v["pen"] == 1 and v["pe"] == 100.0 and v["ttm"] is None               # 沒有整家公司的 EPS（Visa）：市值 100 億 ÷ 近四季淨利 1 億
    v = UCP.valuation({"q": [[*r[:5], -25.0, *r[6:]] for r in q], "cap": [100.0, cal[-1]]}, rec, cal, 60.0)
    assert v["loss"] == 1 and "pe" not in v


def test_align_uses_the_earnings_page_numbers():
    """同一家公司兩個地方不寫出兩個數字：最近一季的營收、淨利與年增照財報分頁；摘要沒有的那一季補一列。"""
    f = _fin(y0=2021)
    end = f["q"][-1][0]
    er = {"in": True, "end": end, "rt": "2026-02-09T16:05", "rev": 170e6, "rev_yoy": 3.2, "rev_src": "sec", "ni": 17e6, "ni_ly": 20e6,
          "rev8": [["2025-09-30", None], ["2025-12-31", 3.2]]}
    g = UCP.growth_rows(UCP.align(f, er))
    assert g[-1][3] == pytest.approx(0.032) and g[-1][2] == 1.7
    assert f["q"][-1][5] == pytest.approx(17.0) and len(f["q"][-1]) == 8          # 原本那一份不動
    a = UCP.align(f, {**er, "end": "2026-03-31", "rev": 2e8, "rev_src": "yts"})
    assert a["q"][-1][0] == "2026-03-31" and a["q"][-1][2] == 200.0 and a["yq"] == 1 and a["q"][-1][6] is None
    assert UCP.align(None, er)["q"][0][0] == end and UCP.align(f, None) is f and UCP.align(f, {"in": False}) is f


def test_held_cards_who_and_table():
    """基金與 ETF 拿著的美股：接在強勢品質股後面、第一段寫誰持有、沒有「為什麼選它」；ETF（沒有財報也沒有分析師預估）不做卡。"""
    cal = _wd("2025-10-28", "2026-10-23")
    c = [50.0 + i * 0.1 for i in range(len(cal))]
    who = {"NVDA": {"n": "NVIDIA", "who": [["全球AI動力成長指數新臺幣", 7.25], ["00409A", 1.0]]}, "TLTW": {"n": "TLT", "who": [["00986D", 5.8]]},
           "KO": {"n": "Coca-Cola", "who": [["全球平衡新臺幣", 1.0]]}, "SN": {"n": "SN", "who": [["美股強勢品質股", None]]}}
    held = {"cal": cal, "d": cal[-1], "s": {k: {"c": c, "m": c, "at": cal[-1]} for k in ("NVDA", "TLTW", "KO")}}
    held["s"]["KO"]["an"] = {"y0": {"e": [3.0]}}
    earn = {"NVDA": {"in": True, "end": "2026-07-26", "rt": "2026-08-26T16:20", "rev": 9e10, "rev_yoy": 100.1, "rev_src": "sec", "ni": 5e10, "ni_ly": 2e10, "ni_yoy": 150.0}}
    res = {"o": ["SN"], "cal": cal, "s": {"SN": {"nm": "SharkNinja", "what": "", "px": 1.0}}}
    UCP._add_held(res, held, who, earn, {}, {})
    assert res["o"] == ["SN", "NVDA", "KO"]
    n = res["s"]["NVDA"]
    assert n["hd"] == 1 and n["why"] == "" and all(_has(n["st"], t) for t in ("誰持有", "復華全球AI動力成長指數", "7.25%", "00409A", "不在選股名單上")) and "cal" not in n
    assert [r[0] for r in res["h"]] == ["NVDA", "KO"] and res["h"][0][5:] == [100.1, 150.0, 2]
    assert res["nm"] == {"SN": "SharkNinja"}


def test_table_uses_the_same_quarter_as_the_card():
    """財報分頁照「這一季」分期，美光那種季底在 12 月初的公司卡片已經有更新的一季：表上的年增率跟卡片走；公布日寫新聞稿那天。"""
    q = [["2025-12-04", "2025-12-18", 100.0, None, None, 10.0, 1.0, 50.0, None, None, None],
         ["2026-09-03", "2026-10-01", 300.0, None, None, 90.0, 9.0, 50.0, 60.0, 9.0, 0.9],
         ["2026-12-03", "2026-12-18", 400.0, None, None, 100.0, 10.0, 50.0, 100.0, -5.0, -0.5]]
    er = {"in": True, "end": "2026-08-31", "rt": "2026-09-30T16:01", "rev": 3e8, "rev_yoy": 400.0, "rev_src": "sec", "ni": 9e7, "ni_ly": 9e6, "ni_yoy": 900.0}
    assert UCP._yoy_last({"q": q}, er, "2026-12-23") == [300.0, "轉盈"]
    assert UCP._yoy_last({"q": q[:2]}, er, "2026-12-23") == [400.0, 900.0]
    assert UCP._yoy_last({"q": q[:1]}, {}, "2026-12-23") == [None, None]         # 一年前的那一季：不寫
    assert UCP.align({"q": q[:2]}, er)["q"][-1][1] == "2026-09-30"


def test_us_label_prefers_the_name_people_use():
    """簡介第一段的公司名：國名去掉、「…公司（SpaceX）」用括號裡那個；「美國銀行」「美國運通」是公司名不拆。"""
    from arm.lab import corepage as C
    for c, want in (("SPCX", "SpaceX"), ("BAC", "美國銀行"), ("NVDA", "輝達"), ("GOOGL", "Alphabet"), ("META", "Meta Platforms"), ("SPOT", "Spotify")):
        assert C.us_label(c)[0] == want, c
    assert C.us_label("GOOGL")[1] == "Google 母公司"


def test_missing_quarter_is_not_treated_as_the_previous_one():
    """中間缺一季（NEE：3 月之後直接是 9 月）：「比上一季」不算，不拿隔了半年的當上一季。"""
    g = UCP.growth_rows(_fin())
    full = {k[0]: k[2] for k in UCP.sx_check(g, {}, ["x"], None)["ck"]}
    gap = {k[0]: k[2] for k in UCP.sx_check(g[:-2] + g[-1:], {}, ["x"], None)["ck"]}
    assert full["racc"] is not None and gap["racc"] is None and gap["ry25"] == full["ry25"]


def _q(e, rev, ni, eps, eq=1000.0):
    return [e, e, rev, None, None, ni, eps, eq, None, None, None]


QS = ["2025-03-31", "2025-06-30", "2025-09-30", "2025-12-31", "2026-03-31", "2026-06-30", "2026-09-30"]


def test_align_recalculates_restated_fourth_quarter():
    """全年重編過的第四季（CRWD 2026-01）：淨利＝摘要那四季合計 − 下一年三季寫的去年同季，EPS 同倍數調，年增不算。"""
    F = {"q": [_q(e, 100.0, n, p) for e, n, p in zip(QS, [-10, -8, -3, 6, 3, 1, 2], [-.1, -.08, -.03, .06, .03, .01, .02])]}
    q12 = [[e, 100e6, 5.0, None if e == "2025-12-31" else 1e6, ly, None, int(e == "2025-12-31")] for e, ly in zip(QS, [None] * 4 + [-9e6, -7e6, -3e6])]
    A = UCP.align(F, {"in": True, "end": "2026-09-30", "rt": "2026-11-23", "rev": 100e6, "rev_yoy": 5.0, "ni": 2e6, "ni_ly": -3e6, "q12": q12})
    r = A["q"][3]
    assert r[5] == 4.0 and r[6] == 0.04 and r[9] == 0 and r[10] == 0           # −15 − (−19)＝4
    assert UCP.growth_rows(A)[3][8] is None


def test_align_uses_one_revenue_basis_and_adds_missing_quarters():
    """NEE：摘要是「合約收入」、最新一季是總營收 → 整條換成總營收；摘要沒有的那一季補上；外國公司（摘要是空的）也有近幾季。"""
    F = {"q": [_q(e, 60.0, 10, .1) for e in QS[:5]]}
    q12 = [[e, 70e6, 3.0, 11e6, None, "2026-07-24", 0] for e in QS]
    er = {"in": True, "end": "2026-09-30", "rt": "2026-10-21", "rev": 70e6, "rev_yoy": 3.0, "ni": 11e6, "rev_src": "yts", "q12": q12, "cur": "EUR", "nii": 1}
    A = UCP.align(F, er)
    assert [r[0] for r in A["q"]] == QS and all(r[2] == 70.0 for r in A["q"]) and A["q"][5][5] == 11.0
    assert [g[3] for g in UCP.growth_rows({**A, "nii": None})] == [0.03] * 7
    assert all(g[6] is None for g in UCP.growth_rows(A))                       # 營收是淨利息收入的不算淨利率
    assert len(UCP.align(None, er)["q"]) == 7 and A["cur"] == "EUR"


def test_stray_dividends_of_an_old_ticker_are_dropped():
    div = [["2025-07-25", .53], ["2025-10-27", .53], ["2026-01-20", .051], ["2026-01-23", .53], ["2026-02-06", .051], ["2026-04-27", .53]]
    assert [d for d, _ in UCP.clean_div(div)] == ["2025-07-25", "2025-10-27", "2026-01-23", "2026-04-27"]
    real = [["2022-03-11", .06], ["2022-06-16", .12], ["2022-09-13", .12], ["2022-12-07", 1.12], ["2023-03-13", 2.0]]      # 真的有配很少的（INSW）
    assert UCP.clean_div(real) == real


def test_estimate_year_moves_on_after_the_year_is_reported():
    F = {"q": [_q(e, 100.0, 1, .1) for e in QS]}
    an = {"y0": {"end": "2025-12-31", "r": [5.0, 5, 5, 9, 4.0]}, "y1": {"end": "2026-12-31"}}
    assert UCP.fix_fy(an, F)["y0"]["end"] == "2026-12-31" and UCP.fix_fy(an, F)["y1"]["end"] == "2027-12-31"
    an2 = {"y0": {"end": "2025-12-31", "r": [5.0, 5, 5, 9, 3.0]}}
    assert UCP.fix_fy(an2, F) == an2


def test_no_pe_when_four_quarters_lose_money():
    """ARR：股數一年多一倍，四季 EPS 相加是正的、淨利合計是負的 → 不寫本益比。"""
    F = {"q": [_q(e, 100.0, n, p) for e, n, p in zip(QS, [5, 5, 5, 20, 20, 20, -80], [.1, .1, .1, .5, .4, .3, -.9])], "sh": [], "sd": ""}
    cal = ["2026-12-22", "2026-12-23"]
    v = UCP.valuation(F, {"c": [11.0, 12.0]}, cal, 12.0)
    assert v.get("loss") == 1 and "pe" not in v


def test_same_company_same_numbers_in_every_peer_table():
    fin = (lambda cap, g, pe, rows, **k: {"g": [["2026-09-30", "2026-10-20", 1, g, None, None, None, 1, None, .1]], "v": {"cap": cap, "pe": pe, **k}, "peer": {"rows": rows}})
    S = {"A": {"fin": fin(100.0, .2, 13.7, [["A", 90.0, .1, .3, None, 9.3, 0], ["B", 80.0, .1, .3, .2, 8.0, 0]])},
         "B": {"fin": fin(120.0, .4, None, [["A", 90.0, .1, .3, None, 9.3, 0], ["C", 10.0, .5, .3, .2, 7.0, 0]], loss=1)}}
    UCP._peer_sync(S)
    assert S["B"]["fin"]["peer"]["rows"][0][:6] == ["A", 100.0, .2, .3, .1, 13.7] == S["A"]["fin"]["peer"]["rows"][1][:6]
    assert S["A"]["fin"]["peer"]["rows"][0][5] is None and S["B"]["fin"]["peer"]["rows"][1][5] == 7.0


def test_high_date_shows_year_when_not_this_year():
    assert UCP._ymd("2025-12-23", "2026-12-23") == "2025/12/23" and UCP._ymd("2026-07-28", "2026-12-23") == "7/28"


def test_net_income_source_is_checked_against_eps():
    """AVAV：Yahoo 兩種口徑各錯一季，用申報的 EPS × 封面股數挑。"""
    F = {"q": [_q("2026-01-31", 408.0, None, -3.15), _q("2026-04-30", 641.6, None, -0.46), _q("2026-07-31", 480.0, None, -0.1)], "sh": [["2026-03-04", "2026-03-11", 50.0], ["2026-06-20", "2026-06-29", 50.8]]}
    q12 = [["2026-01-31", 408e6, None, -243.8e6, None, None, 0, -156.6e6], ["2026-04-30", 641.6e6, None, -24.1e6, None, None, 0, 63.2e6], ["2026-07-31", 480e6, 1.0, -5.1e6, None, None, 0, None]]
    A = UCP.align(F, {"in": True, "end": "2026-07-31", "rt": "2026-09-09", "rev": 480e6, "rev_yoy": 1.0, "q12": q12})
    assert [r[5] for r in A["q"]] == [-156.6, -24.1, -5.1]


def test_short_interest_that_is_not_the_common_stock_is_hidden():
    """BAC、NEE…：Yahoo 給的是特別股的做空（占 0.00%）；CBOE 停在 2018 年——都不寫數字、寫原因。內部人兩邊都是 0 筆的那一行不寫。"""
    a = {"sh": [0.0, 0.0, 1044.0, 793.0, "2026-11-30"], "mh": [0.07, 0.72, 4569.0], "ns": ["6m", 0.0, 0.0, 0.0, None, 0.0, None]}
    c = UCP.chips(a, "2026-12-23")
    assert "sh" not in c and c["shx"] == "cls"
    t = _run_fn("ucCh", json.dumps({"chip": c}))
    assert "不是這檔普通股的" in t and "[做空股數:—" in t and "內部人近" not in t
    b = UCP.chips({"sh": [0.0298, 2.87, 2549419.0, 2578029.0, "2018-08-31"]}, "2026-12-23")
    assert b == {"shx": "old"} and "停住了" in _run_fn("ucCh", json.dumps({"chip": b}))
    assert UCP.chips({"sh": [0.0098, 3.5, 2.6e7, 2.4e7, "2026-11-30"]}, "2026-12-23")["sh"][0] == 0.0098


# ── 第二輪（docs/lab_uscard80_plan.md 第 8 節）：估值、重點、同產業 ──

def _long(px=60.0):
    """五年的股價（每週 50、近一年 60）。"""
    cal = _wd("2025-10-28", "2026-10-23")
    return {"c": [px] * len(cal), "wk": [[d, 50.0, 1000] for d in _wd("2021-10-25", "2025-10-24") if d.endswith(("-03", "-10", "-17", "-24"))]}, cal


def test_valuation_uses_price_to_sales_when_losing_money(monkeypatch):
    monkeypatch.setattr(UCP.UF, "FRESH_D", 400)
    rec, cal = _long()
    f = _fin(eps=(-1.0,) * 20, y0=2021)
    f["sh"] = [["2021-04-30", "2021-05-10", 100.0], ["2022-10-30", "2022-11-09", 100.0], ["2023-10-30", "2023-11-09", 100.0], ["2024-10-30", "2024-11-09", 100.0], ["2025-10-30", "2026-02-09", 100.0]]
    for r in f["q"]:
        r[5] = -10.0
    v = UCP.valuation(f, rec, cal, 60.0)
    rv = sum(r[2] for r in f["q"][-4:])
    assert "pe" not in v and "peh" not in v and v["ps"] == pytest.approx(60 * 100 / rv, abs=0.01)      # 市值 6,000 百萬 ÷ 近四季營收
    assert v["psh"]["n"] >= UCP.PE_MIN_N and v["psm"] and v["psh"]["hi"] >= v["ps"]
    assert "ps" not in UCP.valuation({**f, "nii": 1}, rec, cal, 60.0)                                    # 營收是淨利息收入的不算


def test_valuation_uses_yahoo_totals_for_several_share_classes(monkeypatch):
    """Visa：封面沒有合計股數、也沒有整家公司的 EPS → 市值用 Yahoo 的，近四季 EPS 和自己算的差不多才用。"""
    monkeypatch.setattr(UCP.UF, "FRESH_D", 400)
    rec, cal = _long()
    f = _fin(eps=(None,) * 20, y0=2021)
    f["sh"] = []
    n4 = sum(r[5] for r in f["q"][-4:])
    v = UCP.valuation(f, rec, cal, 60.0, {"ks": [8000e6, 133e6, 9.0, 60 / (8000 / n4), 1, 1]})
    assert v["cap"] == 80.0 and v["pen"] == 1 and v["pe"] == pytest.approx(8000 / n4, rel=1e-3) and "peh" not in v
    assert v["pb"] == pytest.approx(60 / 9.0, abs=0.01) and v["bvps"] == 9.0
    w = UCP.valuation(f, rec, cal, 60.0, {"ks": [8000e6, 133e6, 90.0, 99.0, 1, 1]})                       # Yahoo 的是別的東西：不用
    assert w["pe"] == pytest.approx(8000 / n4, abs=0.01) and w.get("ttm") is None and w["pb"] == pytest.approx(8.0) and "bvps" not in w


def test_valuation_converts_foreign_currency(monkeypatch):
    monkeypatch.setattr(UCP.UF, "FRESH_D", 400)
    rec, cal = _long()
    f = _fin(eps=(None,) * 20, y0=2021)
    f["sh"] = []
    an = {"ks": [8000e6] + [None] * 5, "y0": {"end": "2026-12-31", "e": [2.0]}}
    a, b, c = (UCP.valuation(f, rec, cal, 60.0, an, fx) for fx in (1.0, 1.25, None))
    assert b["pe"] == pytest.approx(a["pe"] / 1.25, abs=0.01) and b["ps"] == pytest.approx(a["ps"] / 1.25, abs=0.01) and b["fpe"] == 24.0
    assert "pe" not in c and "ps" not in c and "fpe" not in c and c["cap"] == 80.0                        # 沒有匯率：換算的都不算


def test_negative_equity_and_new_listing(monkeypatch):
    monkeypatch.setattr(UCP.UF, "FRESH_D", 400)
    rec, cal = _long()
    f = _fin(eps=(1.0,) * 20, y0=2021)
    f["q"][-1][7] = -5.0
    v = UCP.valuation(f, rec, cal, 60.0)
    assert v["eqn"] == 1 and "pb" not in v
    an = {"ks": [2e12, 1.3e10, -68.0, -8.8, None, None], "y0": {"end": "2026-12-31", "e": [0.4]}}
    n = UCP.fin_view(None, {"c": [150.0, 153.0]}, ["2026-12-22", "2026-12-23"], 153.0, an, {"sec": "2026-12-19"})     # 還沒公布過季報
    assert n["g"] == [] and n["v"]["cap"] == 20000.0 and n["v"]["loss"] == 1 and n["v"]["eqn"] == 1 and n["v"]["fpe"] == 382.5


def test_book_value_leaves_out_preferred_stock():
    q = [["2026-09-30", "2026-10-20", 1, 1, 1, 1, 1, 1000.0, None, None, None, None, 200.0]]
    assert UCP._bvps_at(q, [["2026-10-10", "2026-10-20", 100.0]], [], "2026-12-23") == 8.0
    y = (lambda e, p: [e, e, 1, 1, 1, 1, 1, 1000.0, None, None, None, None, p])                          # 只有年報寫特別股的（BAC）：季報沿用最近一次，超過 400 天不用
    sh = [["2026-10-10", "2026-10-20", 100.0]]
    assert UCP._bvps_at([y("2025-12-31", 200.0), y("2026-09-30", None)], sh, [], "2026-12-23") == 8.0
    assert UCP._bvps_at([y("2025-06-30", 200.0), y("2026-09-30", None)], sh, [], "2026-12-23") == 10.0


def test_book_value_uses_yahoo_when_preferred_stock_is_missing(monkeypatch):
    """摩根大通：申報的項目裡沒有特別股，自己算的每股淨值比 Yahoo 高 6% → 用 Yahoo 的、不和過去比；差不多或 Yahoo 比較高的照自己算的。"""
    monkeypatch.setattr(UCP.UF, "FRESH_D", 400)
    rec, cal = _long()
    f = _fin(eps=(1.0,) * 20, y0=2021)
    f["sh"] = [[f"{y}-10-30", f"{y}-11-09", 100.0] for y in range(2021, 2026)]
    own = f["q"][-1][7] / 100
    run = (lambda yb: UCP.valuation(f, rec, cal, 60.0, {"ks": [6000e6, 100e6, yb, None, None, None]}))
    a, b, c = run(own * .94), run(own * .99), run(own * 1.1)
    assert a["bvps"] == pytest.approx(own * .94, abs=.01) and a["pb"] == pytest.approx(60 / (own * .94), abs=.01) and "pbh" not in a
    assert b["bvps"] == c["bvps"] == pytest.approx(own, abs=.01) and "pbh" in b


def test_estimate_of_this_year_comes_from_the_current_trend_cell():
    """博通：Yahoo 今年度那一格是空的（y0.e＝None），「目前的預估」有 19.752 → 用它，不跳到下一個年度（那樣預估本益比會變成 13 倍）。"""
    an = {"y0": {"end": "2026-10-31", "e": None, "eg": 0.6853, "t": [19.752, 19.7]}, "y1": {"end": "2027-10-31", "e": [30.809, 1, 1, 49, 19.752]}}
    a = UCP.fix_fy(an, None)
    assert a["y0"]["e"] == [19.752, None, None, None, 11.72] and a["y1"] == an["y1"] and an["y0"]["e"] is None
    assert UCP.fy_now(a, "2026-09-30")["end"] == "2026-10-31"


def test_restated_quarter_and_changed_last_year_are_not_used_for_margins():
    """全年重編過的第四季：毛利、營業利益、稅前淨利是「重編後的全年 − 重編前的前三季」，不寫；去年的營收後來改過的，利潤率不和它比。"""
    F = {"q": [[*_q(e, 100.0, 5, .05), None, None] for e in QS]}
    for r in F["q"]:
        r[3], r[4], r[UCP.UF.PT] = 60.0, 20.0, 18.0
    q12 = [[e, 100e6, 5.0, 5e6, 5e6, None, int(e == "2025-12-31")] for e in QS]
    A = UCP.align(F, {"in": True, "end": "2026-09-30", "rt": "2026-11-23", "rev": 100e6, "rev_yoy": 5.0, "ni": 5e6, "ni_ly": 5e6, "q12": q12, "yt": [["2025-12-31", 9e6, 8e6, 7e8]]})
    assert A["q"][3][3:5] == [None, None] and A["q"][3][UCP.UF.PT] is None and A["q"][2][4] == 20.0 and A["redo"] == ["2025-12-31"]
    now, ly = [None, None, 107.0, .07], [None, None, 100.0, .1]
    assert UCP.same_ly(now, ly) and not UCP.same_ly([None, None, 107.0, .10], ly) and not UCP.same_ly(now, None) and UCP.same_ly([None, None, 107.0, None], ly)
    q = [10.0, .4, .6, .3, .2, 1.5, .5, .25, None]
    G, _ = UCP.points(_pt_card(q, [9.0, .1, .5, .2, .1, 1.0, .1, .2, None]))
    assert not any("毛利率" in x for x in G)


def test_points_say_so_when_eps_moves_without_the_core_business():
    """Meta：去年被一次性的稅壓低，EPS 多 265%、本業其實少 37%；Alphabet：EPS 少、本業多。有營益率的公司不拿稅前淨利率說好壞（投資損益）。"""
    ly = [100.0, .1, None, .4, .05, 1.0, None, .2, .42]
    run = (lambda rev, om, eps, ey, pt=.42: UCP.points(_pt_card([rev, rev / 100 - 1, None, om, .1, eps, ey, .1, pt], ly)))
    G, W = run(126.0, .2, 3.65, 2.65)
    assert "多 <b>265%</b>，但本業賺的少 37%" in " ".join(W) and "營益率" in " ".join(W) and "EPS" not in " ".join(G)
    assert "少 <b>26%</b>，本業賺的多 30%" in " ".join(run(130.0, .4, .74, -.26)[1])
    assert "本業賺的" not in " ".join(sum(run(130.0, .4, 1.3, .30), []))                                  # 兩個差不多：不多寫
    assert "稅前淨利率" not in " ".join(sum(run(105.0, .4, 1.05, .05, pt=.8), []))
    two = UCP.points(_pt_card([105.0, .05, .68, .10, .1, 1.05, .05, .1, None], [100.0, .1, .72, .05, .05, 1.0, None, .2, None]))      # 兩個走反方向：各寫一條
    assert "營益率 <b>10.0%</b>" in " ".join(two[0]) and "毛利率 <b>68.0%</b>" in " ".join(two[1])
    b = [105.0, .05, None, None, .1, 1.05, .05, .1, .5]
    assert "稅前淨利率 <b>50.0%</b>" in " ".join(UCP.points(_pt_card(b, [100.0, .1, None, None, .05, 1.0, None, .2, .42]))[0])


def test_python_and_browser_round_the_same_way():
    """同一張卡「重點」（Python）和「估值」（瀏覽器）不能一個寫 26.6、一個寫 26.7。"""
    v = [26.65, 24.85, 1.005, -0.25, 1234.5, 0.05, 99.95, 1e6 + .15, 0.2005 * 100, 0.1435 * 100]
    r = subprocess.run([NODE, "-e", f"const v={json.dumps(v)};console.log(JSON.stringify([0,1,2].map(d=>v.map(x=>x.toLocaleString('en-US',{{minimumFractionDigits:d,maximumFractionDigits:d}})))))"], capture_output=True, text=True, timeout=60)
    assert json.loads(r.stdout) == [[UCP._f(x, d) for x in v] for d in (0, 1, 2)] and UCP._f(26.65) == "26.7"
    assert [UCP._pc(x) for x in (.0005, -.12345, 0, None, -.00001)] == ["+0.1%", "−12.3%", "0.0%", "—", "0.0%"]


def test_rank_follows_the_market_caps_on_the_card():
    """SEI：表裡用卡片上的市值重排之後，「排第幾」也要一起動。"""
    fin = (lambda cap, rows, **k: {"g": [["2026-09-30", "2026-10-20", 1, .1, None, None, None, 1, None, .1]], "v": {"cap": cap}, "peer": {"rows": rows, **k}})
    rows = [["B", 90.0, 0, 0, 0, 1, 0], ["C", 80.0, 0, 0, 0, 1, 0], ["A", 70.0, 0, 0, 0, 1, 0], ["D", 60.0, 0, 0, 0, 1, 0]]
    S = {"A": {"fin": fin(85.0, rows, rk=7, ab=2)}}
    UCP._peer_sync(S)
    p = S["A"]["fin"]["peer"]
    assert [r[0] for r in p["rows"]] == ["B", "A", "C", "D"] and p["rk"] == 6


def test_estimate_year_skips_the_reported_one():
    """AVGO 10 月底結帳、12 月公布：那個年度的預估已經沒有用，看下一個年度。"""
    an = {"y0": {"end": "2026-10-31", "e": [11.0]}, "y1": {"end": "2027-10-31", "e": [30.8]}}
    assert UCP.fy_now(an, "2026-11-01")["end"] == "2027-10-31" and UCP.fy_now(an, "2026-08-02")["end"] == "2026-10-31"
    assert UCP.fy_now({"y0": {"end": "2026-10-31", "e": None}}, None) == {} and UCP.fy_now(None, None) == {}


def test_align_fills_blanks_from_yahoo_only_when_sec_has_none():
    f = _fin(y0=2025)
    for r in f["q"]:
        r += [None] * (UCP.NC - len(r))
    f["q"][-2][7] = None
    for j in (3, 4, 7):
        f["q"][-1][j] = None
    e2, e1 = f["q"][-2][0], f["q"][-1][0]
    er = {"in": True, "end": e1, "rt": "2027-02-09", "rev": f["q"][-1][2] * 1e6, "rev_yoy": 10.0, "yt": [[e2, 9e6, 8e6, 7e8], [e1, 6e6, 5e6, 4e8]]}
    q = UCP.align(f, er)["q"]
    assert (q[-1][4], q[-1][7], q[-1][UCP.UF.PT]) == (6.0, 400.0, 5.0)                                    # 整季都沒有申報：三個都用
    assert q[-2][4] == f["q"][-2][4] != 9.0 and q[-2][7] == 700.0 and q[-2][UCP.UF.PT] == 8.0            # 有申報的：營業利益不動，只補空的


def _pt_card(q=None, prev=None, V=None, an=None, tech=None, px=100.0):
    b = [None] * 11
    g = [["2025-09-30", "2025-10-20", *(prev or b[2:])], ["2026-06-30", "2026-07-20", *b[2:]], ["2026-09-30", "2026-10-20", *(q or b[2:])]]
    return {"px": px, "fin": {"g": g, "v": V or {}}, "an": an or {}, "sx": {"tech": tech or {}}}


def test_points_good_and_watch_lists():
    q = [10.0, .4, .6, .3, .2, 1.5, .5, .25, None]
    G, W = UCP.points(_pt_card(q, [10 / 1.4, .1, .5, .2, .1, 1.0, .1, .2, None], {"ttm": 5.0, "pe": 20.0, "peh": {"pct": 10, "n": 260, "p50": 30}}, tech={"rs": 95}))
    T = " ".join(G)
    assert "多 <b>40%</b>" in T and "EPS" in T and "毛利率 <b>60.0%</b>，比去年同一季的 50.0% 高" in T and len(G) == UCP.PT_N and not W
    q[0:9] = [10.0, -.2, .4, .1, .05, -.5, -1.5, .05, None]
    G, W = UCP.points(_pt_card(q, [12.0, .1, .5, .2, .1, 1.0, .1, .2, None], {"ttm": 1.0, "pe": 120.0}, tech={"rs": 12, "m200": 130.0}))
    T = " ".join(W)
    assert not G and "少 <b>20%</b>" in T and "虧損</b>（去年同一季是賺錢的）" in T and "高達 <b>120 倍</b>" in T and "%" not in T.split("虧損")[1][:12]
    G, W = UCP.points(_pt_card(V={"loss": 1, "eqn": 1}, an={"y0": {"end": "2026-12-31", "e": [0.29], "t90": 0.07}, "eh": [["a", 1, .9]] * 4}))
    assert any("虧損" in w for w in W) and any("負的" in w for w in W) and any("從 0.07 <b>調高到 0.29" in g for g in G) and any("近 4 季 EPS 都比" in g for g in G)
    assert UCP.points({}) == ([], [])
    for w in ("保證", "必漲", "建議買", "目標價", "一定"):
        assert w not in " ".join(G + W)


def test_sx_check_loss_means_not_met_instead_of_unknown():
    g = [["2025-09-30", "", 1, .1, .5, .1, .1, -.5, None, None], ["2025-12-31", "", 1, .1, .5, .1, .1, -.5, None, None], ["2026-03-31", "", 1, .2, .5, .1, .1, -.4, None, None],
         ["2026-06-30", "", 1, .3, .5, .1, .1, -.3, None, None], ["2026-09-30", "", 1, .4, .5, .1, .1, -.2, None, None]]
    ck = {r[0]: r[2] for r in UCP.sx_check(g, {"c": [1.0]}, ["2026-12-23"], None, {"loss": 1})["ck"]}
    assert ck["ey25"] is False and ck["eacc"] is False and ck["roe15"] is False and ck["ry25"] is True


def test_rates_roles_and_industry_names_are_in_chinese():
    from arm.lab import uszh as Z
    assert UCP._rate("Equal-Weight") == "中立（Equal-Weight）" and UCP._rate("Top Tier") == "Top Tier" and UCP._rate(None) == ""
    assert Z.role("Chief Executive Officer") == "執行長" and Z.role("Beneficial Owner of more than 10%") == "持股 10% 以上的大股東" and Z.role("X") is None
    G = json.loads((UCP.UF.FIN.parent / "ussx_gics.json").read_text(encoding="utf-8"))["s"]
    assert {v[2] for v in G.values()} <= set(Z.GICS)                                                     # 每一種細產業都有中文


@pytest.mark.skipif(not NODE, reason="沒有 node")
def test_peer_table_switches_to_pretax_margin():
    peer = {"ind": "Diversified Banks", "zh": "大型綜合銀行", "n": 7, "rk": 1, "pt": 1, "nz": ["區域銀行"], "nm": {},
            "rows": [["JPM", 8206.0, .08, None, .18, 13.0, -.03, .381], ["BAC", 3236.0, .03, None, .11, 11.2, -.14, None]]}
    t = _run_fn("ucInd", "'JPM'," + json.dumps({"nm": "摩根大通", "fin": {"peer": peer}}))
    assert "稅前淨利率" in t and "38.1%" in t and "摩根大通市值排第 1" in t and "鄰近的區域銀行" in t and "大型綜合銀行" in t


def _g_noeps():
    """9 季、沒有單季 EPS（Visa、Spotify 這種）：營收 100 → 每季 +10，淨利率 20%，最後一季 40%。"""
    ends = ["2024-09-30", "2024-12-31", "2025-03-31", "2025-06-30", "2025-09-30", "2025-12-31", "2026-03-31", "2026-06-30", "2026-09-30"]
    out = []
    for i, e in enumerate(ends):
        r = [None] * UCP.NC
        r[0], r[1], r[2], r[6] = e, e, 100.0 + 10 * i, 0.4 if i == len(ends) - 1 else 0.2
        out.append(r)
    return out


def test_net_income_stands_in_when_no_quarterly_eps():
    g = _g_noeps()
    n = UCP.ni_rows(g)
    assert UCP.no_eps(g) and [round(x[0], 1) for x in n[-2:]] == [34.0, 72.0]
    assert n[3][1] is None and round(n[-1][1], 3) == round(72 / 28 - 1, 3)          # 去年同一季＝140×20%
    G, W = UCP.points({"fin": {"g": g, "v": {}, "src": {}}})
    assert any("最近一季淨利比去年同一季多 <b>157%</b>" in t for t in G) and not any("EPS" in t for t in G + W)
    ck = UCP.sx_check(g, {"c": [], "m": []}, [], None)["ck"]
    assert ck[0][1].startswith("最新一季淨利") and ck[0][2] is True and ck[1][2] is True
    g[-1][7] = 1.0                                                                  # 有任何一季 EPS 就照 EPS
    assert not UCP.no_eps(g)


@pytest.mark.skipif(not NODE, reason="沒有 node")
def test_net_income_js_matches_python():
    g = _g_noeps()
    js = json.loads(_run_js_ni(g))
    assert [[round(a, 6), None if b is None else round(b, 6)] for a, b in js] == [[round(a, 6), None if b is None else round(b, 6)] for a, b in UCP.ni_rows(g)]


def _run_js_ni(g):
    i = UCP.JS.index("function ucNi(")
    fn = UCP.JS[i:UCP.JS.index("\nfunction ", i + 1)]
    r = subprocess.run([NODE, "-e", fn + f"\nprocess.stdout.write(JSON.stringify(ucNi({json.dumps(g)})));"], capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr
    return r.stdout


def test_short_company_names():
    for a, b in (("Block, Inc.", "Block"), ("Walt Disney Company (The)", "Walt Disney"), ("TKO Group Holdings", "TKO"), ("CorVel Corporation", "CorVel"),
                 ("Dorian LPG Ltd.", "Dorian LPG"), ("Truist Financial", "Truist Financial"), ("Gap", "Gap"), ("Holdings", "Holdings")):
        assert UCP._short(a) == b


@pytest.mark.skipif(not NODE, reason="沒有 node")
def test_technicals_for_newly_listed_company():
    t = _run_fn("ucTa", json.dumps({"sx": {"tech": {"px": 150.0, "m20": 120.0, "m50": None, "m150": None, "m200": None, "hi": 156.0, "lo": 80.0, "rs": None}}}))
    assert "20 日線" in t and "50 日線" not in t.split("上市還不到")[0].replace("150 日線", "") and "上市還不到 200 個交易日" in t and "多頭排列" not in t


def test_real_data_builds_every_card_without_errors(capsys):
    """用 repo 裡現在的資料組一次：fin_view 出錯時頁面只少三段、不會停，測試要看得到。"""
    from arm.lab import earnus as EU, uscard as UC, usfin as UF
    C, H, F = UC.load(), UC.load(UC.HELD), UF.load()
    if not C or not H or not F:
        pytest.skip("沒有資料檔")
    er = EU.build((H.get("cal") or C["cal"])[-1])["rows"]
    bad, n = [], 0
    for D in (C, H):
        for c, s in (D.get("s") or {}).items():
            cl = [v for v in s.get("c") or [] if v is not None]
            try:
                x = UCP.fin_view((F.get("s") or {}).get(c), s, D["cal"], cl[-1] if cl else None, s.get("an"), F, er.get(c) if isinstance(er, dict) else None, c, D.get("fx"))
            except Exception as e:                                                  # noqa: BLE001
                bad.append(f"{c} {type(e).__name__}: {e}")
                continue
            n += 1 if x and x.get("g") else 0
    assert not bad and n >= 60, (bad[:5], n)
