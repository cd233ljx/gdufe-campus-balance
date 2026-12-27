"""Exercise the Vue interface in isolated headless Edge with no campus traffic."""
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import sys
import threading
from playwright.sync_api import sync_playwright, expect

ROOT = Path(__file__).resolve().parents[1]
dev = len(sys.argv)>1
output = ROOT / ".local" / ("polish" if dev else "screens")
output.mkdir(parents=True,exist_ok=True)

class Static(SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass

with ThreadingHTTPServer(("127.0.0.1",0), partial(Static,directory=str(ROOT/"dist"))) as server, sync_playwright() as pw:
    threading.Thread(target=server.serve_forever,daemon=True).start()
    url = f"http://127.0.0.1:{server.server_port}/"
    if dev:
        url=sys.argv[1]
        assert url.startswith('http://127.0.0.1:')
    browser = pw.chromium.launch(channel="msedge", headless=True)
    page = browser.new_page(viewport={"width":1080,"height":745},locale="zh-CN",timezone_id="Asia/Shanghai")
    errors = []
    page.on("pageerror",lambda e:errors.append(str(e)))
    page.route("**/*",lambda route:route.continue_() if route.request.url.startswith(url) else route.abort())
    page.set_default_timeout(12000)
    page.on("console",lambda m: print("console",m.type,m.text[:140]) if m.type=="error" else None)
    page.goto(url)
    def click(name):
        page.get_by_role("button",name=name,exact=True).first.click()
    def capture(name):
        page.wait_for_timeout(700)
        page.screenshot(path=output/(name+".png"))
        dims=page.locator("main").evaluate("(e)=>[e.scrollWidth-e.clientWidth,e.scrollHeight-e.clientHeight]")
        print(name,dims)
        assert dims[0] <= 1
        return dims
    expect(page.get_by_role("heading",name="宿舍概览")).to_be_visible()
    expect(page.locator("canvas")).to_be_visible()
    assert capture("overview")[1] <= 2
    for width,height in [(920,760),(740,565)]:
        page.set_viewport_size({"width":width,"height":height})
        assert capture(f"home-{width}")[1]<=2
    page.set_viewport_size({"width":1080,"height":745})
    click("查看详情")
    canvas=page.locator("canvas").first.element_handle()
    click("30 天")
    assert canvas.evaluate("c => c.isConnected"),"Changing a range should preserve the chart"
    expect(page.get_by_role("button",name="30 天")).to_have_attribute("aria-pressed","true")
    capture("trend")
    click("校园卡")
    expect(page.get_by_text("校园一卡通")).to_be_visible()
    capture("card")
    click("查询记录")
    page.get_by_role('combobox',name='查询项目').click()
    page.get_by_role('option',name='自来水',exact=True).click()
    click("下一页")
    expect(page.locator("tbody tr").first).to_contain_text("自来水")
    capture("history")
    click("校园网")
    capture("network")
    page.locator(".rail-settings").click()
    page.locator("form input").first.fill("50")
    click("应用到预览")
    click("概览")
    expect(page.get_by_text("余额偏低")).to_be_visible()
    page.locator(".identity").click()
    expect(page.get_by_role("dialog")).to_be_visible()
    capture("connect")
    page.keyboard.press("Escape")
    expect(page.get_by_role("dialog")).not_to_be_visible()
    expect(page.locator(".identity")).to_be_focused()
    page.locator(".rail-settings").click()
    page.wait_for_timeout(500)
    capture("settings")
    page.emulate_media(reduced_motion="reduce")
    page.reload()
    expect(page.locator("canvas")).to_be_visible()
    click('查看详情')
    click('90 天')
    expect(page.get_by_role('button', name='90 天')).to_have_attribute('aria-pressed','true')
    assert page.locator(".page").evaluate("e => getComputedStyle(e).opacity")=="1"
    assert not errors,errors
    browser.close()
    server.shutdown()
