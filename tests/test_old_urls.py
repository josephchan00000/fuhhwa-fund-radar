"""舊網址都轉得到＋新頂欄（docs/lab_ia_v5_plan.md 第 10 節第 4 段的驗收、第 22 節）。

改版前頂欄六格：台股景氣 x9m.html、美股景氣 x9mu.html、泡沫 x9b.html、訊號總覽 x9o.html、策略 x9.html#v=mac、個股 x9.html，
再加更早的大神策略 x9x.html。這些網址與當時常用的參數（#s=訊號、#i=指標、#r=研究卡、#p=實測區、#tw／#ind 泡沫段、
#i=xs:市場:策略、?v=分頁、#s=代號 個股卡、#co=代號 公司卡、#gl 名詞、#v=compass）用無頭瀏覽器一個一個打開，
看最後落在哪一頁、畫面是不是那個位置。整站用 tests/conftest.py 的 labsite（和用字測試共用同一次建頁）。"""
import pytest

pytest.importorskip("playwright.sync_api")


def _open(b, url, wait=1500, ctx=None):
    pg = ctx.new_page() if ctx else b.new_page(viewport={"width": 1280, "height": 900})
    errs = []
    pg.on("pageerror", lambda e: errs.append(str(e)))
    pg.goto(url, wait_until="load")
    pg.wait_for_timeout(wait)
    return pg, errs


def _where(pg):
    """→ (檔名, ?查詢, #hash)；Vercel 的 cleanUrls 在本機沒有，檔名帶 .html。"""
    return pg.evaluate("() => [location.pathname.split('/').pop(), location.search, location.hash]")


# (舊網址, 落在哪一頁, 查詢, 畫面條件（JS，回 true）, 說明)
CASES = (
    ("x9m.html", "x9m.html", "", "document.querySelector('.apptab a.on').dataset.k === 'mkt'"
     " && document.querySelector('.ixsw a.on').textContent === '台股'", "舊頂欄「台股景氣」＝市場・台股"),
    ("x9mu.html", "x9mu.html", "", "document.querySelector('.apptab a.on').dataset.k === 'mkt'"
     " && document.getElementById('ixc').dataset.ix === 'spx'", "舊頂欄「美股景氣」＝市場・S&P 500"),
    ("x9b.html", "x9m.html", "", "document.getElementById('bub').getBoundingClientRect().top < 400",
     "舊頂欄「泡沫」＝市場頁最下面的泡沫"),
    ("x9o.html", "x9m.html", "", "document.getElementById('all') !== null", "舊頂欄「訊號總覽」＝市場・台股（全部指標在頁面裡）"),
    ("x9.html#v=mac", "x9.html", "?v=mac&m=tw", "document.querySelector('#tabs a[data-t=mac]').classList.contains('on')"
     " && document.title === '研究紀錄'", "舊頂欄「策略」＝研究紀錄・總經策略"),
    ("x9.html", "x9.html", "", "document.querySelector('#tabs a[data-t=tw]').classList.contains('on')"
     " && document.querySelectorAll('.apptab a.on').length === 0 && !!document.getElementById('pkcal-tw')",
     "舊頂欄「個股」＝選股・台股（2026-11-12 起選股不在頂欄，直接開照樣到台股）"),
    ("x9.html?v=us", "x9.html", "?v=us", "!!document.getElementById('pkcal-us') && document.title !== '研究紀錄'", "選股・美股"),
    ("x9.html?v=strat", "x9.html", "?v=strat", "document.querySelector('#tabs a[data-t=strat]').classList.contains('on')"
     " && document.title === '研究紀錄'", "原本配置頁的策略表＝研究紀錄・全部策略"),
    ("x9.html?at=cf-tw-h", "x9.html", "?v=plan&m=tw", "document.querySelector('#tabs a[data-t=plan]').classList.contains('on')"
     " && document.title === '研究紀錄' && Math.abs(document.getElementById('cf-tw-h').getBoundingClientRect().top) < 300",
     "原本配置頁的一段（例 06:35 推播的連結）＝研究紀錄・交易計畫的那一段"),
    ("x9.html?v=us&at=cf-us-w", "x9.html", "?v=plan&m=us", "document.querySelector('#tabs a[data-t=plan]').classList.contains('on')"
     " && Math.abs(document.getElementById('cf-us-w').getBoundingClientRect().top) < 300", "原本配置・美股的一段"),
    ("x9x.html", "x9.html", "?v=mac&m=tw", "document.querySelector('#tabs a[data-t=mac]').classList.contains('on')",
     "更早的大神策略頁"),
    ("x9x.html#i=xs:spx:rsi2", "x9.html", None, "S.mmk === 'spx' && !!(document.getElementById('m-rsi2') || document.getElementById('ms-rsi2'))",
     "大神策略的一條策略＝總經策略那一條"),
    ("x9o.html#s=tw:heat:Dfund:hot", "x9m.html", "", "!document.getElementById('sgp').hidden"
     " && document.getElementById('sgp').innerText.includes('基本面')", "訊號總覽的一個台股訊號＝市場頁的指標面板"),
    ("x9o.html#i=tw:Dfund", "x9m.html", "", "!document.getElementById('sgp').hidden", "訊號總覽的一個台股指標"),
    ("x9o.html#s=spx:heat:Dfund:hot", "x9mu.html", "", "document.getElementById('ixc').dataset.ix === 'spx'"
     " && !document.getElementById('sgp').hidden", "訊號總覽的一個美股訊號＝美股市場頁的指標面板"),
    ("x9o.html#s=ndx:heat:Dfund:hot", "x9mu.html", "", "document.getElementById('ixc').dataset.ix === 'ndx'"
     " && !document.getElementById('sgp').hidden", "美股其他指數先切到那個指數"),
    ("x9o.html#r=tw:crash", "x9r.html", "", "document.getElementById('rfull').open", "研究卡＝研究紀錄頁的完整研究表"),
    ("x9o.html#p=A1:tw", "x9r.html", "", "document.getElementById('rfull') !== null", "實測區＝研究紀錄頁"),
    ("x9b.html#tw", "x9m.html", "", "document.getElementById('bub').getBoundingClientRect().top < 400", "泡沫頁的台股卡"),
    ("x9b.html#ndx", "x9mu.html", "", "document.getElementById('ixc').dataset.ix === 'ndx'"
     " && document.getElementById('bub').getBoundingClientRect().top < 400", "泡沫頁的那斯達克 100 卡"),
    ("x9b.html#ind", "x9r.html", "", "document.getElementById('bub-ind') !== null", "泡沫頁的產業段＝研究紀錄頁"),
    ("x9.html?v=opp", "x9.html", "?v=opp", "document.querySelector('#tabs a[data-t=stg]').classList.contains('on')",
     "個股策略・這一期（研究紀錄）"),
    ("x9.html?v=bo&at=bo-sig", "x9.html", "?v=bo", "Math.abs(document.getElementById('bo-sig').getBoundingClientRect().top) < 300",
     "後台的一段"),
    ("x9.html#s=2330", "x9.html", "?v=stk", "!document.getElementById('dv').hidden && document.getElementById('dvin').innerText.includes('2330')",
     "個股卡"),
    ("x9.html#co=2330", "x9.html", "?v=stk", "!document.getElementById('dv').hidden", "公司卡"),
    ("x9.html#gl", "x9.html", "", "!document.getElementById('gl').hidden", "名詞"),
    ("x9m.html#v=compass", "x9m.html", "", "document.querySelector('.hview[data-view=phase]') && !document.querySelector('.hview[data-view=phase]').hidden",
     "舊的羅盤畫面＝階段時間軸"),
    ("x9.html#q", "x9.html", "?v=stk", "!document.getElementById('cos').hidden", "別頁頂欄的「查公司」"),
)


@pytest.mark.parametrize("old,page,query,cond,what", CASES, ids=[c[0] for c in CASES])
def test_old_url_lands(labsite, old, page, query, cond, what):
    b, base, _ = labsite
    pg, errs = _open(b, f"{base}/{old}", wait=2500 if "#" in old else 1500)
    try:
        f, q, _ = _where(pg)
        assert f == page, (what, f)
        if query is not None:
            assert q == query, (what, q)
        for _ in range(40):                    # 跳段是平滑捲動，機器忙的時候 1.5 秒還沒停（2026-12-27）：最多再等 8 秒，條件不變
            ok = pg.evaluate(f"() => {{ try {{ return !!({cond}); }} catch (e) {{ return 'ERR ' + e; }} }}")
            if ok is True:
                break
            pg.wait_for_timeout(200)
        assert ok is True, (what, ok)
        assert not errs, (what, errs)
    finally:
        pg.close()


def test_research_data_downloads_only_when_opened(labsite):
    """研究紀錄才用的資料（x9d.json；docs/lab_pick_light_plan.md）：打開選股頁不抓、第一次進研究紀錄抓一次；抓不到寫原因、可以重試。"""
    b, base, _ = labsite
    pg = b.new_page(viewport={"width": 390, "height": 844})
    errs, got = [], []
    pg.on("pageerror", lambda e: errs.append(str(e)))
    pg.on("request", lambda r: got.append(r.url) if "x9d.json" in r.url else None)
    try:
        pg.goto(f"{base}/x9.html", wait_until="load")
        pg.evaluate("() => { go('us'); go('stk'); go('chip'); go('idx'); go('tw'); }")
        pg.wait_for_timeout(300)
        assert not got
        pg.route("**/x9d.json*", lambda r: r.abort())
        pg.evaluate("() => go('plan')")
        pg.wait_for_selector("#lterr", timeout=5000)
        pg.unroute("**/x9d.json*")
        pg.click("#lterr")
        pg.wait_for_selector("#main .sec", timeout=5000)
        n = len(got)
        pg.evaluate("() => { go('strat'); go('bo'); go('mac'); }")
        pg.wait_for_timeout(300)
        assert n == 2 and len(got) == 2 and not errs, (n, got, errs)
    finally:
        pg.close()


def test_candidate_link_opens_card(labsite):
    """全部策略表（研究紀錄）的候選列連到 x9r.html#cand-c###：研究紀錄頁打開那張卡（research_page.OPEN_JS）並捲到那裡。"""
    import re
    b, base, out = labsite
    ids = re.findall(r'<details[^>]* id="(cand-c\d{3})"', (out / "x9r.html").read_text(encoding="utf-8"))
    if not ids:
        pytest.skip("還沒有候選")
    pg, errs = _open(b, f"{base}/x9r.html#{ids[-1]}", wait=1500)
    try:
        st = pg.evaluate("(k) => { const e = document.getElementById(k); return [e.open, Math.round(e.getBoundingClientRect().top)]; }", ids[-1])
        assert st[0] is True and abs(st[1]) < 200, st
        assert not errs, errs
    finally:
        pg.close()


def test_top_bar_links_and_memory(labsite):
    """頂欄：2026-11-12 起只剩「市場」一格（記住上次看的市場）；右邊小字的名詞、查公司在選股頁是頁內打開，其他頁連到研究紀錄、選股頁。"""
    b, base, _ = labsite
    ctx = b.new_context(viewport={"width": 1280, "height": 900})  # 同一個瀏覽器設定檔（localStorage 共用）
    try:
        pg, errs = _open(b, f"{base}/x9mu.html#ix=ndx", ctx=ctx)
        assert pg.evaluate("() => [...document.querySelectorAll('.apptab a')].map(a => a.dataset.k)") == ["mkt"]
        lk = pg.evaluate("() => [...document.querySelectorAll('.applk a')].map(a => [a.textContent, a.getAttribute('href')])")
        assert lk == [["研究紀錄", "x9r.html"], ["名詞", "x9r.html#mth"], ["查公司", "x9.html#q"]]
        pg.close()
        pg, errs2 = _open(b, f"{base}/x9.html?v=us", ctx=ctx)
        assert pg.evaluate("() => document.querySelector('.apptab a[data-k=mkt]').getAttribute('href')") == "x9mu.html#ix=ndx"
        assert pg.evaluate("() => document.querySelectorAll('.apptab a.on').length") == 0
        pg.evaluate("() => document.querySelector('.applk .glk').click()")
        assert pg.evaluate("() => !document.getElementById('gl').hidden")                  # 名詞：頁內面板
        pg.evaluate("() => { document.getElementById('glx').click(); document.querySelector('.coqb').click(); }")
        assert pg.evaluate("() => !document.getElementById('cos').hidden && document.activeElement.id === 'coq'")   # 查公司：搜尋框
        pg.keyboard.press("Escape")
        assert pg.evaluate("() => document.getElementById('cos').hidden")
        pg.close()
        pg, errs3 = _open(b, f"{base}/x9m.html", ctx=ctx)
        assert pg.evaluate("() => document.querySelector('.apptab a[data-k=pick]')") is None
        pg.close()
        pg, errs4 = _open(b, f"{base}/x9.html", ctx=ctx)                 # 市場紀錄已換成台股
        assert pg.evaluate("() => document.querySelector('.apptab a[data-k=mkt]').getAttribute('href')") == "x9m.html"
        pg.close()
        pg, errs5 = _open(b, f"{base}/x9r.html", ctx=ctx)                 # 研究紀錄頁：不亮、連到上次的市場
        assert pg.evaluate("() => document.querySelectorAll('.apptab a.on').length") == 0
        assert pg.evaluate("() => [...document.querySelectorAll('.apptab a')].map(a => a.getAttribute('href'))") == ["x9m.html"]
        assert pg.evaluate("() => document.querySelector('.applk a[aria-current]').textContent") == "研究紀錄"
        pg.close()
        assert not (errs + errs2 + errs3 + errs4 + errs5)
    finally:
        ctx.close()


@pytest.mark.parametrize("w", (320, 360, 375, 390, 414))
def test_phone_top_bar_fits(labsite, w):
    """手機：頂欄不橫捲；360px 以上兩格、小字、深淺色、主頁在同一列；320px 小字換到第二列。"""
    b, base, _ = labsite
    for url in ("x9m.html", "x9.html", "x9r.html"):
        pg = b.new_page(viewport={"width": w, "height": 800})
        pg.goto(f"{base}/{url}", wait_until="load")
        pg.wait_for_timeout(600)
        r = pg.evaluate("""() => { const t = document.querySelector('.top'), rs = [...t.children].filter(e => e.offsetParent !== null)
          .map(e => e.getBoundingClientRect()), mid = rs.map(r => r.top + r.height / 2).sort((a, b) => a - b);
          let rows = 1; for (let i = 1; i < mid.length; i++) if (mid[i] - mid[i - 1] > 12) rows++;
          const lk = document.querySelector('.applk').getBoundingClientRect(), ap = document.querySelector('.apptab').getBoundingClientRect();
          return {sw: document.documentElement.scrollWidth, cw: document.documentElement.clientWidth, rows,
                  right: Math.max(...rs.map(r => r.right)), lkBelow: lk.top > ap.bottom - 2}; }""")
        assert r["sw"] <= r["cw"] and r["right"] <= w, (url, w, r)
        if w >= 360:
            assert r["rows"] == 1, (url, w, r)
        else:
            assert r["rows"] == 2 and r["lkBelow"], (url, w, r)            # 小字在第二列（兩格、深淺色、主頁在第一列）
        pg.close()


@pytest.mark.parametrize("w", (360, 390))
def test_phone_no_sideways_scroll_with_everything_open(labsite, w):
    """手機：收起來的段落全部打開也不能整頁左右捲（2026-10-23 第 4 段量到：配置頁「細節」裡的表 1,213px 寬、
    市場頁泡沫的產業那一行在 320px 不換行）；交易計畫（原本的配置，研究紀錄）「細節」的圖要有樣式（只顯示手機版那張、不是整片黑塊）。"""
    b, base, _ = labsite
    for url in ("x9m.html", "x9mu.html", "x9.html", "x9.html?v=us", "x9.html?v=strat", "x9.html?v=plan&m=tw", "x9.html?v=plan&m=us"):
        pg = b.new_page(viewport={"width": w, "height": 800})
        pg.goto(f"{base}/{url}", wait_until="load")
        pg.wait_for_timeout(1000)
        pg.evaluate("() => document.querySelectorAll('main details').forEach(d => { d.open = true; })")
        pg.wait_for_timeout(300)
        sw = pg.evaluate("() => document.documentElement.scrollWidth")
        assert sw <= w, (url, w, sw)
        if url.startswith("x9.html") and pg.evaluate("() => !!document.querySelector('.cfpln .plnch')"):
            st = pg.evaluate("""() => { const d = document.querySelector('.cfpln .plnch.plnchd'), m = document.querySelector('.cfpln .plnch.plnchm'),
              p = document.querySelector('.cfpln .plnpp'); return [d && getComputedStyle(d).display, m && getComputedStyle(m).display,
              p && getComputedStyle(p).fill]; }""")
            assert st[0] == "none" and st[1] == "block" and st[2] == "none", (url, st)   # 手機只顯示手機版圖、線不是填滿的黑塊
        pg.close()


def test_us_held_table_search_and_card_download(labsite):
    """基金與 ETF 拿著的美股（docs/lab_uscard80_plan.md）：選股・美股最下面有表、手機不用左右捲；點公司開卡片，只下載那一檔所在的那一份；
    這批卡片寫「誰持有」「體質檢查」；查公司打代號、中文名都找得到美股。"""
    b, base, _ = labsite
    from arm.lab import page
    pg, errs = _open(b, f"{base}/x9.html?v=us", wait=1000)
    try:
        pg.set_viewport_size({"width": 390, "height": 800})
        rows = pg.evaluate("() => (UCD && UCD.h || []).map(r => [r[0], r[1]])")
        if not rows:
            pytest.skip("還沒有持有那一批的股價（ussx_card_held.json）")
        got = []
        pg.on("request", lambda r: got.append(r.url) if "x9uc" in r.url else None)
        t = pg.evaluate("() => {const w=document.querySelector('#pk-us-h .tw');return [w.scrollWidth-w.clientWidth, document.querySelectorAll('#pk-us-h tbody tr:not([hidden])').length]}")
        assert t[0] <= 1 and t[1] == min(12, len(rows)), t
        if len(rows) > 12:
            pg.click("#ucha")
            assert pg.evaluate("() => document.querySelectorAll('#pk-us-h tbody tr:not([hidden])').length") == len(rows)
        hd = pg.evaluate("() => UCD.h.map(r => r[0])")[0]
        pg.click(f'#pk-us-h a[data-us="{hd}"]')
        pg.wait_for_selector("#uc-co", timeout=5000)
        assert pg.evaluate("() => location.hash") == f"#us={hd}" and len(got) == 1 and f"x9uc-{page.ser_key(hd)}.json" in got[0]
        if pg.evaluate("c => !!UCD.s[c].hd", hd):
            tabs = pg.evaluate("() => document.querySelector('#dv').innerText")
            assert "誰持有" in tabs and "體質檢查" in tabs and "為什麼選它" not in tabs
        pg.keyboard.press("Escape")
        pg.wait_for_timeout(300)
        for q in (hd.lower(), rows[0][1][:3]):
            pg.evaluate("() => {if(document.getElementById('cos').hidden)document.querySelector('.coqb').click()}")
            pg.wait_for_timeout(200)
            pg.fill("#coq", q)
            pg.wait_for_timeout(300)
            assert hd in pg.evaluate("() => document.querySelector('#cos').innerText"), q
        assert not errs, errs
    finally:
        pg.close()


def test_us_card_clicks_and_direct_link(labsite):
    """美股個股卡（配置頁 v2 第 4 步；2026-10-28 起在選股・美股）：美股列點了打開卡片（#us=代號）、‹ › 與左右鍵照頁面上的順序換檔、
    Esc 關掉回到原頁；直接打開 x9.html#us=代號 落在選股・美股並打開卡片；手機 320～414px 卡片不左右捲。"""
    b, base, _ = labsite
    pg, errs = _open(b, f"{base}/x9.html?v=us", wait=1000)
    try:
        codes = pg.evaluate("() => [...document.querySelectorAll('#main a.cfrow[data-us]')].map(a => a.dataset.us)")
        if not codes:
            pytest.skip("美股強勢品質股沒在用（判定沒過或還沒有每週紀錄）")
        st = "() => [location.hash, !document.getElementById('dv').hidden, (document.querySelector('#dvin .ttl b') || {}).textContent || '']"
        pg.click("#main a.cfrow[data-us] >> nth=0")
        pg.wait_for_timeout(400)
        h, vis, ttl = pg.evaluate(st)
        assert h == f"#us={codes[0]}" and vis and ttl, (h, vis, ttl)
        for s in ("#uc-st", "#uc-why", "#uc-px", "#uc-an", "#uc-co"):
            assert pg.query_selector(f"#dvin {s}") is not None, s
        order = pg.evaluate("() => UCD.o")
        if len(order) > 1:
            pg.click("#nx")
            pg.wait_for_timeout(300)
            assert pg.evaluate(st)[0] == f"#us={order[1]}"
            pg.keyboard.press("ArrowLeft")
            pg.wait_for_timeout(300)
            assert pg.evaluate(st)[0] == f"#us={order[0]}"
        pg.keyboard.press("Escape")
        pg.wait_for_timeout(400)
        h, vis, _ = pg.evaluate(st)
        assert h == "" and not vis and pg.evaluate("() => location.search") == "?v=us"
        assert not errs, errs
    finally:
        pg.close()
    pg, errs = _open(b, f"{base}/x9.html#us={codes[0]}", wait=1200)
    try:
        assert pg.evaluate("() => [S.tab, location.search, !document.getElementById('dv').hidden]") == ["us", "?v=us", True]
        assert not errs, errs
    finally:
        pg.close()
    for w in (320, 360, 390, 414):
        pg = b.new_page(viewport={"width": w, "height": 800})
        try:
            pg.goto(f"{base}/x9.html?v=us#us={codes[0]}", wait_until="load")
            pg.wait_for_timeout(900)
            sw = pg.evaluate("() => [document.documentElement.scrollWidth, document.getElementById('dv').scrollWidth]")
            assert max(sw) <= w, (w, sw)
        finally:
            pg.close()


def test_options_page_stock_tab_embeds_pick_page(labsite):
    """盤前・選擇權頁的「個股」分頁（2026-11-12）：點到才載入 x9.html；框裡的選股頁收起主分頁、返回主頁與「.」，連到別頁的連結開在整個視窗。"""
    b, base, _ = labsite
    pg, errs = _open(b, f"{base}/x9op.html", wait=800)
    try:
        assert pg.evaluate("() => document.getElementById('stkf').getAttribute('src')") is None      # 還沒點：不載入
        pg.evaluate("() => document.querySelector('.optab a[data-t=stk]').click()")
        pg.wait_for_timeout(3000)
        st = pg.evaluate("""() => { const f = document.getElementById('stkf'), d = f.contentDocument;
            return {src: f.getAttribute('src'), hash: location.hash, pm: document.getElementById('pm').hidden,
                    inop: d.documentElement.classList.contains('inop'),
                    tab: getComputedStyle(d.querySelector('.apptab')).display, opq: d.querySelector('.opq') ? getComputedStyle(d.querySelector('.opq')).display : 'none',
                    tw: !!d.getElementById('pkcal-tw'), h: f.getBoundingClientRect().height}; }""")
        assert st["src"] == "x9.html" and st["hash"] == "#stk" and st["pm"] is True
        assert st["inop"] is True and st["tab"] == "none" and st["opq"] == "none" and st["tw"] is True and st["h"] > 300
        pg.evaluate("() => document.getElementById('stkf').contentDocument.querySelector('.applk a[href=\"x9r.html\"]').click()")
        pg.wait_for_timeout(1500)
        assert _where(pg)[0] == "x9r.html"                                                     # 研究紀錄開在整個視窗
        assert not errs, errs
    finally:
        pg.close()
