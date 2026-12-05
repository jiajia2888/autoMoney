import copy
import unittest

import httpx

from wechat_bridge_probe import Bridge, ProbeError, local_url, normalize, probe, unwrap


def video(vid="18446744073709551610", author="sample@finder"):
    return {"id": vid, "objectNonceId": "not-a-login-token", "contact": {"username": author, "nickname": "Sample"},
            "objectDesc": {"description": "Test"}, "favCount": 10001, "likeCount": 100,
            "commentCount": 2, "forwardCount": 3}


class ProbeTest(unittest.TestCase):
    def bridge(self, transform=None):
        self.requests = []

        def handle(req):
            self.requests.append((req.url.path, dict(req.url.params)))
            if req.url.path.endswith("status"):
                value = {"client_list": [{"fresh": True}], "search_ready_clients": 1, "profile_ready_clients": 1}
            elif req.url.path.endswith("search"):
                second = bool(req.url.params["next_marker"])
                items = [video("18446744073709551610"), video("18446744073709551611")]
                value = {"objectList": [items[0], items[1]] if not second else [items[0], video("18446744073709551612")],
                         "lastBuffer": "opaque-cursor-with-private-material" if not second else ""}
            else:
                value = {"object": video(req.url.params["object_id"])}
            if transform:
                value = transform(req, copy.deepcopy(value))
            return httpx.Response(200, json={"code": 0, "data": {"data": value}})

        bridge = Bridge("http://127.0.0.1:2026", transport=httpx.MockTransport(handle))
        self.addCleanup(bridge.close)
        return bridge

    def test_two_pages_detail_and_cross_page_dedup_preserve_large_ids(self):
        report = probe(self.bridge(), "test", 1)
        self.assertTrue(report["ok"])
        self.assertEqual([d["object_id"] for d in report["details"]], ["18446744073709551610", "18446744073709551612"])
        self.assertEqual(report["details"][0]["counts"]["favCount"], 10001)
        self.assertFalse(report["checks"]["metric_semantics_verified"])
        self.assertNotIn("opaque-cursor-with-private-material", str(report))
        searches = [q for path, q in self.requests if path.endswith("search")]
        self.assertEqual(len(searches), 2)
        self.assertEqual(searches[1]["next_marker"], "opaque-cursor-with-private-material")

    def test_last_buff_cursor_alias_is_accepted(self):
        def transform(req, value):
            if req.url.path.endswith("search") and "lastBuffer" in value:
                value["lastBuff"] = value.pop("lastBuffer")
            return value
        report = probe(self.bridge(transform), "test", 1)
        self.assertTrue(report["ok"])
        searches = [q for path, q in self.requests if path.endswith("search")]
        self.assertEqual(searches[1]["next_marker"], "opaque-cursor-with-private-material")

    def test_wrong_detail_author_stops(self):
        def transform(req, value):
            if req.url.path.endswith("profile"):
                value["object"]["contact"]["username"] = "wrong@finder"
            return value
        with self.assertRaisesRegex(ProbeError, "身份不一致"):
            probe(self.bridge(transform), "test")

    def test_wrong_detail_video_stops(self):
        def transform(req, value):
            if req.url.path.endswith("profile"):
                value["object"]["id"] = "wrong"
            return value
        with self.assertRaisesRegex(ProbeError, "身份不一致"):
            probe(self.bridge(transform), "test")

    def test_repeated_cursor_stops(self):
        def transform(req, value):
            if req.url.path.endswith("search"):
                value["lastBuffer"] = "repeated"
            return value
        with self.assertRaisesRegex(ProbeError, "游标重复"):
            probe(self.bridge(transform), "test", 1)

    def test_multiple_active_clients_stop_before_search(self):
        def transform(req, value):
            if req.url.path.endswith("status"):
                value["client_list"] = [{"fresh": True}, {"fresh": True}]
            return value
        with self.assertRaisesRegex(ProbeError, "多个活跃"):
            probe(self.bridge(transform), "test")
        self.assertEqual(len(self.requests), 1)

    def test_unknown_counts_remain_unknown_and_do_not_pass(self):
        def transform(req, value):
            if req.url.path.endswith("profile"):
                value["object"].pop("favCount")
            return value
        report = probe(self.bridge(transform), "test", 1)
        self.assertFalse(report["ok"])
        self.assertIsNone(report["details"][0]["counts"]["favCount"])

    def test_invalid_counts_are_not_zero(self):
        for raw in (True, -1, 1.5, "10001"):
            item = video()
            item["favCount"] = raw
            with self.assertRaises(ProbeError):
                normalize(item)

    def test_nested_business_errors_are_rejected(self):
        with self.assertRaises(ProbeError):
            unwrap({"code": 0, "data": {"baseResponse": {"ret": -1}}})

    def test_remote_and_embedded_credentials_are_rejected(self):
        for value in ("http://example.com:2026", "http://127.0.0.1:2026/path", "http://secret@127.0.0.1:2026", "https://127.0.0.1:2026"):
            with self.assertRaises(ProbeError):
                local_url(value)


if __name__ == "__main__":
    unittest.main()
