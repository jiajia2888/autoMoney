"""Read-only acceptance of the real local AI menu and ComfyUI iframe.

Run with .venv/Scripts/python.exe from the repo root; requires 9011 and 8188.
No model inference, media upload, or business writes are submitted.
"""
import json
from pathlib import Path
from playwright.sync_api import sync_playwright


def main():
    with sync_playwright() as p:
        browser = p.chromium.launch(channel='chrome', headless=True)
        page = browser.new_page(viewport={'width': 1500, 'height': 1000})
        errors, writes = [], []
        page.on('pageerror', lambda err: errors.append(str(err)))

        def only_read(route):
            if route.request.method not in ('GET', 'HEAD', 'OPTIONS'):
                writes.append(route.request.url)
                route.abort()
            else:
                route.continue_()

        page.route('**/*', only_read)
        page.goto('http://127.0.0.1:9011/', wait_until='domcontentloaded')
        page.locator('nav [data-view="localai"]').click()
        page.wait_for_function("document.querySelector('[data-ai-status]').dataset.online === 'true'")
        assert page.locator('#view-localai').is_visible()
        assert '本地 AI 工作台' in page.locator('#pageTitle').inner_text()
        assert '本机模型独立测试' in page.locator('#pageDesc').inner_text()
        assert '已加载' in page.locator('[data-ai-nodes]').inner_text()
        assert page.locator('#view-production').is_hidden()
        for name in ('voice', 'digital-human', 'wan22', 'wardrobe'):
            res = page.request.get(f'http://127.0.0.1:9011/assets/local-ai-workflows/{name}.json')
            assert res.status == 200
            graph = res.json()
            assert graph['nodes']
        page.locator('[data-ai-load]').click()
        frame = page.frame_locator('#view-localai iframe')
        frame.locator('body').wait_for(state='visible', timeout=30000)
        frame.locator('canvas').first.wait_for(state='visible', timeout=30000)
        assert page.locator('#view-localai iframe').is_visible()
        assert not errors, errors
        assert not writes, writes
        Path('.local/checks').mkdir(parents=True, exist_ok=True)
        page.screenshot(path='.local/checks/local-ai-menu.png', full_page=True)
        # An offline response must remove the ready actions, not leave stale green state.
        page.route('**/api/v1/local-ai/status', lambda route: route.fulfill(
            content_type='application/json', body=json.dumps({'code': 0, 'data': {
                'online': False, 'message': 'ComfyUI 未就绪', 'nodes': {}}}, ensure_ascii=False)))
        page.locator('[data-ai-check]').click()
        page.wait_for_function("document.querySelector('[data-ai-status]').dataset.online === 'false'")
        assert page.locator('[data-ai-load]').is_disabled()
        assert page.locator('[data-ai-direct]').is_hidden()
        browser.close()
        print('PASS: real menu/status/templates/iframe; offline UI fixture; no inference or writes')


if __name__ == '__main__':
    main()
