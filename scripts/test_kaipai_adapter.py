import json
import unittest
from pathlib import Path
import importlib.util

spec = importlib.util.spec_from_file_location("kaipai_adapter", Path(__file__).with_name("kaipai_adapter.py"))
ka = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ka)


class FakeClient:
    def __init__(self, fail=False):
        self.fail = fail
        self.calls = []

    def get_params_field_options(self, material_id, path):
        self.calls.append((material_id, path))
        if self.fail:
            raise RuntimeError("boom")
        return {"items": [{"value": "SEC0002", "label": "台式综艺", "preview": {"type": "image", "url": "https://x/a.png"}}]}


def entry():
    return {"material_id": "SKM0011", "name": "网感模板", "params_schema": {"properties": {"parameter": {"properties": {
        "enable_quick_cut": {"type": "boolean"},
        "material_id": {"type": "string", "options_source": {"id": "smart_edit_templates"}}}}}}}


class InlineOptionsTest(unittest.TestCase):
    def test_options_fetched_only_for_options_source_fields(self):
        c, item = FakeClient(), entry()
        ka._inline_options(c, item)
        props = item["params_schema"]["properties"]["parameter"]["properties"]
        self.assertEqual(c.calls, [("SKM0011", "/parameter/material_id")])
        self.assertEqual(props["material_id"]["options"], [{"value": "SEC0002", "label": "台式综艺", "preview": "https://x/a.png"}])
        self.assertNotIn("options", props["enable_quick_cut"])

    def test_option_failure_is_reported_not_hidden(self):
        item = entry()
        ka._inline_options(FakeClient(fail=True), item)
        spec = item["params_schema"]["properties"]["parameter"]["properties"]["material_id"]
        self.assertNotIn("options", spec)
        self.assertIn("boom", spec["options_error"])


class ResultURLTest(unittest.TestCase):
    def test_finds_nested_video_url(self):
        url, _ = ka._extract_result_url({"data": {"media_info_list": [{"media_data": "https://cdn/x/out.mp4?sig=1"}]}})
        self.assertEqual(url, "https://cdn/x/out.mp4?sig=1")

    def test_no_url_means_empty(self):
        self.assertEqual(ka._extract_result_url({"msg": "ok", "img": "https://cdn/x.png"})[0], "")


if __name__ == "__main__":
    unittest.main()
