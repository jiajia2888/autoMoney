import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
import asyncio
from xhs_collector import (
    NetworkError,
    canonical_id,
    goto_with_retry,
    load_credentials,
    login_expires_at,
    network_error_code,
    normalize_post,
    parse_metric,
)


class XhsCollectorTest(unittest.TestCase):
    def test_canonical_id_parsing(self):
        valid_id = "5f23d4e60000000001006e8b"
        self.assertEqual(canonical_id(valid_id), valid_id)
        self.assertEqual(canonical_id(f"https://www.xiaohongshu.com/user/profile/{valid_id}"), valid_id)
        self.assertEqual(canonical_id(f"https://www.xiaohongshu.com/user/profile/{valid_id}?tab=notes"), valid_id)
        with self.assertRaises(ValueError):
            canonical_id("https://www.douyin.com/user/MS4wLjABAAAA")
        with self.assertRaises(ValueError):
            canonical_id("not-a-valid-id")

    def test_parse_metric(self):
        self.assertEqual(parse_metric(123), 123)
        self.assertEqual(parse_metric("456"), 456)
        self.assertEqual(parse_metric("1.2万"), 12000)
        self.assertEqual(parse_metric("3.5w"), 35000)
        self.assertEqual(parse_metric("10万+"), 100000)
        self.assertEqual(parse_metric(None), 0)
        self.assertEqual(parse_metric("abc"), 0)

    def test_normalize_post_normal_and_video(self):
        nid = "6724a1b2000000001d02c89f"
        raw = {
            "id": nid,
            "displayTitle": "秋季养生笔记",
            "desc": "秋天多喝汤水，润燥降火。",
            "cover": {"urlDefault": "https://ci.xiaohongshu.com/cover.jpg"},
            "interactInfo": {"likedCount": "2.4万", "commentCount": 350, "collectedCount": "1.2万"},
            "time": 1730000000000,
        }
        res = normalize_post(raw)
        self.assertIsNotNone(res)
        self.assertEqual(res["platform_id"], nid)
        self.assertEqual(res["url"], f"https://www.xiaohongshu.com/explore/{nid}")
        self.assertEqual(res["title"], "秋季养生笔记")
        self.assertEqual(res["likes"], 24000)
        self.assertEqual(res["comments"], 350)
        self.assertEqual(res["favorites"], 12000)
        self.assertTrue(res["published_at"].startswith("2024-"))

    def test_load_credentials(self):
        with TemporaryDirectory() as d:
            p = Path(d) / "xhs-creds.json"
            p.write_text(json.dumps({
                "cookie": "a1=xyz; sec_poison_id=poison123; acw_tc=dup1; web_session=sess123",
                "user_agent": "Mozilla/5.0",
            }))
            raw, ua, cookies = load_credentials(p)
            self.assertEqual(ua, "Mozilla/5.0")
            self.assertEqual(len(cookies), 2)
            self.assertEqual([c["name"] for c in cookies], ["a1", "web_session"])
            self.assertNotIn("sec_poison_id", raw)


    def test_structured_cookies_keep_expiry_only_when_matching_header(self):
        with TemporaryDirectory() as d:
            p = Path(d) / "xhs-creds.json"
            p.write_text(json.dumps({
                "cookie": "a1=xyz; web_session=new",
                "user_agent": "Mozilla/5.0",
                "cookies": [
                    {"name": "a1", "value": "xyz", "domain": ".xiaohongshu.com", "path": "/", "expires": 1900000000, "httpOnly": False, "secure": False, "sameSite": "Lax"},
                    {"name": "web_session", "value": "old", "domain": ".xiaohongshu.com", "path": "/", "expires": 1900000000},
                    {"name": "evil", "value": "x", "domain": ".example.com", "path": "/", "expires": 1900000000},
                ],
            }))
            _, _, cookies = load_credentials(p)
            by = {c["name"]: c for c in cookies}
            self.assertEqual(set(by), {"a1", "web_session"})
            self.assertEqual(by["a1"]["expires"], 1900000000.0)
            self.assertEqual(by["web_session"]["value"], "new")
            self.assertNotIn("expires", by["web_session"])

    def test_login_expires_at(self):
        self.assertIsNone(login_expires_at([{"name": "web_session", "value": "s", "expires": -1}]))
        self.assertTrue(login_expires_at([{"name": "web_session", "value": "s", "expires": 1900000000}]).startswith("2030-"))

    def test_network_error_code(self):
        self.assertEqual(network_error_code("Page.goto: net::ERR_TUNNEL_CONNECTION_FAILED at https://x"), "ERR_TUNNEL_CONNECTION_FAILED")
        self.assertEqual(network_error_code("Page.goto: Timeout 30000ms exceeded."), "TIMEOUT")
        self.assertIsNone(network_error_code("小红书登录已失效或尚未登录"))

    def test_goto_retries_network_errors_then_reports_not_login(self):
        class Page:
            calls = 0

            async def goto(self, url, **kw):
                Page.calls += 1
                raise RuntimeError("Page.goto: net::ERR_TUNNEL_CONNECTION_FAILED at " + url)

        with self.assertRaises(NetworkError) as cm:
            asyncio.run(goto_with_retry(Page(), "https://www.xiaohongshu.com/x", delays=(0, 0)))
        self.assertEqual(Page.calls, 3)
        msg = str(cm.exception)
        self.assertIn("网络连接失败", msg)
        self.assertIn("无需扫码", msg)
        self.assertNotIn("登录", msg)

    def test_goto_recovers_after_transient_error_and_passes_other_errors(self):
        class Flaky:
            calls = 0

            async def goto(self, url, **kw):
                Flaky.calls += 1
                if Flaky.calls == 1:
                    raise RuntimeError("Page.goto: net::ERR_CONNECTION_RESET")
                return "ok"

        self.assertEqual(asyncio.run(goto_with_retry(Flaky(), "u", delays=(0,))), "ok")

        class Broken:
            async def goto(self, url, **kw):
                raise RuntimeError("Target page, context or browser has been closed")

        with self.assertRaises(RuntimeError):
            asyncio.run(goto_with_retry(Broken(), "u", delays=(0,)))


if __name__ == "__main__":
    unittest.main()
