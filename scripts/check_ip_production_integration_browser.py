"""Read-only live UI verification; never submits a GPU task."""
import json
from pathlib import Path
from playwright.sync_api import sync_playwright
ROOT=Path(__file__).resolve().parent.parent
with sync_playwright() as p:
    browser=p.chromium.launch(channel='chrome',headless=True)
    page=browser.new_page(viewport={'width':1440,'height':1100});errors=[]
    page.on('pageerror',lambda e:errors.append(str(e)))
    page.goto('http://127.0.0.1:9011/',wait_until='domcontentloaded')
    assert page.locator('[data-do="localIPAnimation"]').count()==1
    page.evaluate("window.IPVideoBatch.importCopies([{title:'接入检查',text:'投流，自然流就掉了？这话我听得太多了。'}])")
    page.wait_for_function("!document.getElementById('ipVideoSubmit').disabled")
    assert page.locator('#ipVideoVoice').input_value()=='instruct2'
    assert float(page.locator('#ipVoiceSpeed').input_value())==1.12
    assert page.locator('#ipPresenterStability').input_value()=='reanchor8'
    assert page.locator('[data-ip-copy-title="0"]').input_value()=='接入检查'
    assert page.locator('[data-ip-copy-text="0"]').input_value()=='投流，自然流就掉了？这话我听得太多了。'
    assert page.locator('#ipVideoError').inner_text()==''
    page.screenshot(path=str(ROOT/'.local/checks/ip-production-ready.png'),full_page=True)
    assert not errors,errors
    browser.close()
    print('PASS live production entry/imported text/approved profile; no generation submitted')
