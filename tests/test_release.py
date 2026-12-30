"""Run against synthetic HTML in a temporary Chrome profile. No site requests."""
import json
import os
import shutil
from pathlib import Path
from playwright.sync_api import sync_playwright, expect

EXT = Path(__file__).resolve().parents[1] / "extension"


def test_release(tmp_path):
    copy = tmp_path / "extension"
    shutil.copytree(EXT, copy)
    manifest = json.loads((copy/"manifest.json").read_text(encoding="utf8"))
    assert set(manifest["permissions"]) == {"activeTab","scripting","storage","nativeMessaging","alarms"}
    assert manifest["host_permissions"] == ["https://www.avito.ru/*"]
    # Discover the random extension ID only in this isolated test build.
    manifest["background"] = {"service_worker":"test.js"}
    (copy/"test.js").write_text("chrome.runtime.onInstalled.addListener(()=>{});")
    (copy/"manifest.json").write_text(json.dumps(manifest))
    with sync_playwright() as pw:
        ctx = pw.chromium.launch_persistent_context(
            str(tmp_path/"profile"), channel="chromium", headless=True,
            executable_path=os.getenv("TEST_CHROME"),
            args=[f"--disable-extensions-except={copy}", f"--load-extension={copy}",
                  "--disable-background-networking"])
        try:
            worker = ctx.service_workers[0] if ctx.service_workers else ctx.wait_for_event("serviceworker")
            page = ctx.new_page()
            page.goto(worker.url.rsplit("/",1)[0]+"/popup.html")
            for theme in ("light","dark"):
                page.emulate_media(color_scheme=theme)
                page.click("#demo")
                expect(page.locator("#count")).to_contain_text("· 2")
            with page.expect_download() as downloaded:
                page.click("#json")
            data=json.loads(downloaded.value.path().read_text(encoding="utf8"))
            assert [r["price"] for r in data] == ["1100","4300"]
            assert page.evaluate("cell(' =1+1')").startswith("\"'")
            with page.expect_download() as downloaded:
                page.click("#csv")
            assert len(downloaded.value.path().read_text(encoding="utf-8-sig").splitlines())==3
            page.once("dialog",lambda dialog:dialog.accept())
            page.click("#clear")
            expect(page.locator("#count")).to_contain_text("· 0")
            page.click("#scan")
            expect(page.locator("#result")).to_contain_text("выдач")
            fixture=ctx.new_page()
            fixture.route("**/*", lambda route:route.fulfill(content_type="text/html; charset=utf-8",body="""
            <h1>Учебный дом</h1>
            <div data-marker="str-booking-widget">
              <div data-marker="guests-select-input">10 взрослых</div>
              <input placeholder="Выберите даты" readonly>
              <button data-date="2030-01-10">10</button>
              <button data-date="2030-01-11" onclick="document.querySelector('input').value='10 — 11 янв'">11</button>
              <div id="amount">Итого 15000 ₽</div>
              <button type="button" onclick="document.title='clicked'">Отправить заявку</button>
            </div>"""))
            fixture.goto("http://127.0.0.1/doma_dachi_kottedzhi/demo_123456")
            fixture.add_script_tag(path=str(EXT/"calendar.js"))
            quote="checkDates({quote:{id:'123456',start:'2030-01-10',end:'2030-01-11',guests:10}})"
            result=fixture.evaluate(quote)
            assert result.get("canSend") and result["total"]==15000,result
            assert fixture.title()!="clicked"
            fixture.evaluate("amount.innerText='Итого 18000 ₽'")
            assert fixture.evaluate("av1t0Confirm()") is False
            assert fixture.title()!="clicked"
            fixture.evaluate("document.querySelectorAll('button')[1].disabled=true")
            assert fixture.evaluate(quote)["status"]=="departure_disabled"
            fixture.evaluate("document.querySelectorAll('button')[1].disabled=false")
            fixture.evaluate("document.body.insertAdjacentHTML('beforeend','<div role=alert>Минимум 2 ночи</div>')")
            assert fixture.evaluate(quote)["status"]=="restricted"
            fixture.evaluate("document.querySelector('[role=alert]').remove()")
            assert fixture.evaluate(quote)["canSend"]
            assert fixture.evaluate("av1t0Confirm()") is True
            assert fixture.title()=="clicked"
            assert fixture.evaluate("av1t0Confirm()") is False
        finally:
            ctx.close()
