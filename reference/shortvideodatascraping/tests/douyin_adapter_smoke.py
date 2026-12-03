"""Exercise the browser adapter with local official-response-shaped fixtures.

This does not validate access to the real Douyin platform.
"""
import asyncio
import json
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import parse_qs, urlsplit

from app.douyin.browser import Browser

V1 = "7434243434343434343"
V2 = "7434243434343434344"
RAW = {"aweme_id":V1, "desc":"本地适配夹具", "author":{"uid":"12345","nickname":"测试作者"},
       "video":{"cover":{"url_list":["https://p3.byteimg.com/test.jpg"]}}, "statistics":{"comment_count":2}}


async def main():
    async with Browser(headless=True) as browser:
        async def mock(route):
            p = urlsplit(route.request.url)
            if "/aweme/v1/web/general/search/" in p.path:
                body = {"status_code":0, "has_more":0, "data":[{"aweme_info":RAW}, {"aweme_info":{**RAW,"aweme_id":V2}}]}
            elif "/aweme/v1/web/aweme/detail/" in p.path:
                body = {"status_code":0, "aweme_detail":RAW}
            elif "/aweme/v1/web/comment/list/reply/" in p.path:
                query = parse_qs(p.query)
                assert query.get("browser_name") == ["Chrome"]
                assert "a_bogus" not in query
                body = {"status_code":0, "has_more":0, "comments":[{"cid":"234567", "text":"回复", "reply_id":"123456"}]}
            elif "/aweme/v1/web/comment/list/" in p.path:
                body = {"status_code":0, "has_more":0, "comments":[{"cid":"123456", "aweme_id":V1, "text":"一级评论", "reply_comment_total":1,
                    "reply_comment":[]}]}
            elif p.path.startswith("/search/"):
                return await route.fulfill(content_type="text/html", body="<html><title>搜索夹具</title><body><main></main><script>fetch('/aweme/v1/web/general/search/single/?keyword=fixture')</script></body></html>")
            elif p.path == "/":
                return await route.fulfill(content_type="text/html", body="<html><title>首页夹具</title><body><input data-e2e='searchbar-input' onkeydown=\"if(event.key==='Enter')fetch('/aweme/v1/web/general/search/single/?keyword=fixture')\"></body></html>")
            elif p.path.startswith("/video/"):
                html = f"<html><title>作品夹具</title><body><main>作品</main><div data-e2e='comment-item'><span>一级评论</span><button onclick=\"fetch('/aweme/v1/web/comment/list/reply/?item_id={V1}&comment_id=123456&cursor=0&count=3&browser_name=Chrome')\">展开1条回复</button></div><script>fetch('/aweme/v1/web/aweme/detail/?aweme_id={V1}');fetch('/aweme/v1/web/comment/list/?aweme_id={V1}&browser_name=Chrome&a_bogus=expired-fixture-signature')</script></body></html>"
                return await route.fulfill(content_type="text/html", body=html)
            else:
                return await route.fulfill(status=404)
            await route.fulfill(content_type="application/json", body=json.dumps(body))
        await browser.context.route("**/*", mock)
        # Reproduce the observed case where a reply reaches the browser but the
        # page's wrapped fetch promise never settles.
        await browser.context.add_init_script("""const nativeFetch = window.fetch.bind(window);
          window.fetch = (...args) => {
            const response = nativeFetch(...args);
            return String(args[0]).includes('/comment/list/reply/')
              ? response.then(() => new Promise(() => {})) : response;
          };""")
        task = SimpleNamespace(kind="keyword",target="fixture",max_videos=2,max_comments=10,replies=True,download=False)
        discovery = await browser.discover(task)
        assert discovery["complete"] and [v["id"] for v in discovery["queue"]] == [V1,V2]
        detail = await browser.detail(discovery["queue"][0]["url"], task, Path("unused.part"))
        assert detail["complete"] and detail["video"]["aweme_id"] == V1
        assert [c["content"] for c in detail["comments"]] == ["一级评论","回复"]
        assert detail["comments"][1]["root_id"] == "123456"
    print(json.dumps({"passed":True,"source":"local response fixtures","videos":2,"comments":2}))


if __name__ == "__main__":
    asyncio.run(main())
