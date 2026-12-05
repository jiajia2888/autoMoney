"""Isolated browser acceptance of the keyword search UI; all writes use fixtures.

Run from the repo root with the workspace server listening on 9011.
This checks UI behavior, not real WeChat API availability.
"""
import copy
import json
from pathlib import Path
from urllib.parse import urlparse

from playwright.sync_api import sync_playwright


def main():
    destination = Path('.local/checks')
    destination.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as p:
        browser = p.chromium.launch(channel='chrome', headless=True)
        page = browser.new_page(viewport={'width': 1440, 'height': 1000})
        errors, writes = [], []
        page.on('pageerror', lambda e: errors.append(str(e)))
        task = None
        active = None
        records = []
        accounts = []
        cart = {}
        reject_cart = False
        result = {
            'object_id': '18446744073709551610', 'author_id': 'test@finder',
            'author_name': '测试作者', 'title': '搜索测试 <script>alert(1)</script> ' + '长标题' * 50,
            'fav_count': 10001, 'like_count': None, 'comment_count': 2,
            'forward_count': 3, 'detail_verified': False,
        }

        def fulfill(route, data):
            route.fulfill(status=200, content_type='application/json', body=json.dumps({'code': 0, 'data': data}))

        def fixture(route):
            nonlocal task, active, records, accounts
            req = route.request
            path = urlparse(req.url).path
            if path.startswith('/api/v1/wechat/search/'):
                suffix = path.removeprefix('/api/v1/wechat/search')
                if req.method != 'GET':
                    writes.append(path)
                if suffix == '/status':
                    fulfill(route, {'state': 'ready', 'message': '隔离测试：搜索已就绪', 'clients': 1, 'search_ready': True, 'detail_ready': True})
                elif suffix.endswith('/cart'):
                    if req.method == 'POST':
                        if reject_cart:
                            route.fulfill(status=400, content_type='application/json', body=json.dumps({'code': 1, 'message': 'fixture cart failure'}))
                            return
                        for oid in req.post_data_json['object_ids']:
                            cart[oid] = {'video_id': int(oid[-2:]), 'selected': True, 'downloaded': False}
                    fulfill(route, cart)
                elif suffix == '/tasks' and req.method == 'GET':
                    fulfill(route, records)
                elif suffix == '/tasks' and req.method == 'POST':
                    payload = req.post_data_json
                    task = {'id': 'a' * 32, 'keyword': payload['keyword'], 'state': 'running' if payload['keyword'] == 'cancel' else 'paused', 'message': '隔离测试结果', 'pages': 1, 'target_pages': 2, 'scanned': 2, 'duplicates': 1, 'has_more': True, 'results': [copy.deepcopy(result)], 'created_at': '2026-12-03T00:00:00Z'}
                    active = task
                    records = [task]
                    fulfill(route, task)
                elif suffix.endswith('/next'):
                    task['pages'] = 2
                    task['state'] = 'done'
                    task['has_more'] = False
                    task['results'].append({**result, 'object_id': '18446744073709551611'})
                    fulfill(route, task)
                elif suffix.endswith('/detail'):
                    task['results'][0]['detail_verified'] = True
                    fulfill(route, task['results'][0])
                elif suffix.endswith('/cancel'):
                    task['state'] = 'cancelled'
                    fulfill(route, task)
                elif req.method == 'DELETE':
                    task = None
                    records = []
                    fulfill(route, {'deleted': True})
                else:
                    fulfill(route, active)
            elif path == '/api/v1/cart':
                if req.method == 'DELETE':
                    writes.append(path)
                    for oid in list(cart):
                        if cart[oid]['video_id'] in req.post_data_json['video_ids']:
                            del cart[oid]
                fulfill(route, [{'video_id': x['video_id'], 'platform': 'wx', 'title': 'fixture video', 'account_name': 'fixture author', 'ip_id': 0} for x in cart.values()])
            elif path == '/api/v1/accounts':
                if req.method == 'POST':
                    writes.append(path)
                    accounts.append({'platform_account_id': req.post_data_json['input'], 'id': 1})
                    fulfill(route, accounts[-1])
                else:
                    fulfill(route, accounts)
            else:
                if req.method != 'GET':
                    raise AssertionError('unmocked write: ' + req.method + ' ' + path)
                route.continue_()

        page.route('**/api/v1/**', fixture)
        page.goto('http://127.0.0.1:9011/', wait_until='domcontentloaded')
        page.locator('#wxSearchNav').click()
        page.locator('#wxSearchKeyword').fill('风景')
        page.locator('#wxSearchStart').click()
        page.wait_for_function("document.querySelectorAll('[data-wxs-detail]').length === 1")
        assert '18446744073709551610' in page.locator('#wxSearchResults').inner_text()
        assert '未知' in page.locator('#wxSearchResults').inner_text()
        assert page.locator('#wxSearchResults script').count() == 0
        page.locator('[data-wxs-detail]').click()
        page.wait_for_function("document.querySelector('#wxSearchResults').textContent.includes('作品与作者 ID 一致')")
        page.locator('#wxSearchNext').click()
        page.wait_for_function("document.querySelectorAll('[data-wxs-detail]').length === 2")
        page.locator('#wxSearchSelectAll').check()
        assert page.locator('#wxSearchAdd').inner_text().endswith('（1）')
        page.locator('#wxSearchAdd').click()
        page.wait_for_function("document.querySelector('#wxSearchAddMessage').textContent.includes('新增 1 位')")
        assert len(accounts) == 1
        # Single selection uses the same persistent cart and badge as discovery.
        page.locator('[data-wxs-cart]').first.click()
        page.wait_for_function("document.querySelector('[data-wxs-cart]').getAttribute('aria-pressed') === 'true'")
        assert page.locator('#cartNavCount').inner_text() == '1'
        page.reload(wait_until='domcontentloaded')
        page.locator('#wxSearchNav').click()
        page.wait_for_function("document.querySelector('[data-wxs-cart]')?.getAttribute('aria-pressed') === 'true'")
        page.locator('[data-wxs-cart]').first.click()
        page.wait_for_function("document.querySelector('[data-wxs-cart]').getAttribute('aria-pressed') === 'false'")
        assert not cart
        page.locator('#wxSearchSelectAll').check()
        reject_cart = True
        page.locator('#wxSearchCart').click()
        page.wait_for_function("document.querySelector('#wxSearchError').textContent.includes('fixture cart failure')")
        assert page.locator('[data-wxs-object]:checked').count() == 2
        assert not cart
        reject_cart = False
        page.locator('#wxSearchCart').click()
        page.wait_for_function("document.querySelectorAll('[data-wxs-cart][aria-pressed=true]').length === 2")
        assert len(cart) == 2
        assert page.locator('#cartNavCount').inner_text() == '2'
        page.locator('#wxSearchViewCart').click()
        page.wait_for_function("!document.querySelector('#view-cart').hidden && document.querySelectorAll('[data-cart-remove]').length === 2")
        page.locator('[data-cart-remove]').first.click()
        page.wait_for_function("document.querySelectorAll('[data-cart-remove]').length === 1")
        page.locator('#wxSearchNav').click()
        page.wait_for_function("document.querySelectorAll('[data-wxs-cart][aria-pressed=true]').length === 1")
        for width in (1440, 1100, 390):
            page.set_viewport_size({'width': width, 'height': 1000})
            page.wait_for_timeout(100)
            overflow = page.evaluate('document.documentElement.scrollWidth - window.innerWidth')
            assert overflow == 0, (width, overflow)
        page.set_viewport_size({'width': 1440, 'height': 1000})
        page.screenshot(path=str(destination / 'wechat-search-fixture.png'), full_page=True)
        page.locator('#platform-xhs').click()
        assert not page.locator('#wxSearchNav').is_visible()
        assert not page.locator('#view-wxsearch').is_visible()
        page.locator('#platform-wx').click()
        page.locator('#wxSearchNav').click()
        page.locator('#wxSearchKeyword').fill('cancel')
        page.locator('#wxSearchStart').click()
        page.wait_for_function("!document.querySelector('#wxSearchCancel').disabled")
        page.locator('#wxSearchCancel').click()
        page.wait_for_function("document.querySelector('#wxSearchSummary').textContent.includes('已取消')")
        page.locator('#wxSearchDelete').click()
        page.wait_for_function("document.querySelector('#wxSearchTasks').textContent.includes('暂无搜索任务')")
        assert not errors, errors
        print(json.dumps({'fixture_only': True, 'page_errors': errors, 'writes_intercepted': writes, 'widths': [1440, 1100, 390], 'authors_added_in_fixture': len(accounts)}))
        browser.close()


if __name__ == '__main__':
    main()
