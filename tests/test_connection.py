"""Opt-in Windows smoke test after installation, separate Chrome profile and loopback only."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import threading
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
from playwright.sync_api import sync_playwright, expect


class Marketplace(BaseHTTPRequestHandler):
    def do_GET(self):
        detail = self.path.endswith("_123456")
        self.send_response(429 if "blocked" in self.path else 200)
        self.send_header("Content-Type","text/html; charset=utf-8")
        self.end_headers()
        if detail:
            html = """<h1>Лампа</h1><p itemprop="description">Новая лампа</p>
            <div data-marker="str-booking-widget"><div data-marker="guests-select-input">10 взрослых</div>
            <input placeholder="Выберите даты" readonly>
            <button data-date="2099-01-10">10</button>
            <button data-date="2099-01-11" onclick="document.querySelector('input').value='10 — 11 янв'">11</button>
            <div>Итого 15000 ₽</div><button type="button">Отправить заявку</button></div>"""
        else:
            html = '<article data-id="123456"><a data-marker="item-title" href="/moskva/dom/lamp_123456">Лампа</a><span itemprop="price">1 100 ₽</span></article>'*2
        self.wfile.write(html.encode())


@pytest.mark.skipif(not os.getenv("AV1T0_SMOKE"), reason="requires installed bridge on Windows")
def test_connection(tmp_path,request):
    import winreg
    root = Path(os.environ["LOCALAPPDATA"])/"av1t0"
    name = "org.av1t0.test"+uuid.uuid4().hex
    reg = "Software\\Google\\Chrome\\NativeMessagingHosts\\"+name
    manifest = json.loads((root/"native.json").read_text())
    manifest.update(name=name,path=str(tmp_path/"host.cmd"))
    native = tmp_path/"native.json"
    native.write_text(json.dumps(manifest))
    for file in ("bridge.py","host.cmd"):
        shutil.copyfile(root/file,tmp_path/file)
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER,reg) as key:
        winreg.SetValueEx(key,"",0,winreg.REG_SZ,str(native))
    request.addfinalizer(lambda:winreg.DeleteKey(winreg.HKEY_CURRENT_USER,reg))
    ext = tmp_path/"extension"
    shutil.copytree(root/"extension",ext)
    server = ThreadingHTTPServer(("127.0.0.1",0),Marketplace)
    threading.Thread(target=server.serve_forever,daemon=True).start()
    origin = "http://127.0.0.1:"+str(server.server_port)
    m = json.loads((ext/"manifest.json").read_text(encoding="utf8"))
    m["host_permissions"]=["http://127.0.0.1/*"]
    (ext/"manifest.json").write_text(json.dumps(m))
    worker = ext/"assistant.js"
    worker.write_text(worker.read_text(encoding="utf8").replace("https://www.avito.ru",origin).replace("org.av1t0.parser",name),encoding="utf8")
    extract = ext/"extract.js"
    extract.write_text(extract.read_text(encoding="utf8").replace(
        r"/^https:\/\/(?:(?:www|m)\.)?avito\.ru$/.test(u.origin)",f"u.origin==='{origin}'"),encoding="utf8")
    with sync_playwright() as pw:
        ctx = pw.chromium.launch_persistent_context(str(tmp_path/"profile"),headless=True,
            executable_path=os.getenv("TEST_CHROME"),channel="chromium",args=[
                f"--disable-extensions-except={ext}",f"--load-extension={ext}","--disable-background-networking"])
        try:
            sw = ctx.service_workers[0] if ctx.service_workers else ctx.wait_for_event("serviceworker")
            page = ctx.new_page()
            page.goto(sw.url.rsplit("/",1)[0]+"/popup.html")
            expect(page.locator("#connection")).to_contain_text("есть",timeout=8000)
            before = len(ctx.pages)
            def call(name, **args):
                req = dict(jsonrpc="2.0",id=1,method="tools/call",params=dict(name=name,arguments=args))
                out = subprocess.check_output([sys.executable,"-I",str(tmp_path/"bridge.py")],
                    input=json.dumps(req).encode()+b"\n",timeout=48)
                result=json.loads(out)["result"]
                page.wait_for_function("document.readyState==='complete'")
                assert len(ctx.pages)==before
                return json.loads(result["content"][0]["text"])
            status=call("avito_status",demo=True)
            assert status["chrome"]=="online" and status["extension"]==m["version"]
            assert sum(item["price"] for item in status["rows"])==5400
            assert not call("avito_status").get("rows")
            sw.evaluate("channel.disconnect(); channel=undefined; connect()")
            expect(page.locator("#connection")).to_contain_text("есть",timeout=8000)
            assert call("avito_status")["chrome"]=="online"
            result = call("avito_search",city="Москва",query="лампа",max_price=1200)
            assert result.get("rows") and len(result["rows"])==1,result
            assert call("avito_item",id="123456")["rows"][0]["description"]=="Новая лампа"
            quote=call("avito_dates",id="123456",start="2099-01-10",end="2099-01-11",guests=10)
            assert quote.get("total")==15000 and "canSend" not in quote,quote
            assert "error" in call("avito_item",id="987654")
            assert call("avito_search",city="moskva",query="blocked")["error"]=="ACCESS_STOP"
            assert call("avito_status")["remainingPauseSeconds"]>0
        finally:
            ctx.close()
            server.shutdown()
