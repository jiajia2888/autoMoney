import importlib.util
import unittest
from pathlib import Path


SCRIPT = Path(__file__).with_name("local_subtitle_render.py")
SPEC = importlib.util.spec_from_file_location("local_subtitle_render", SCRIPT)
renderer = importlib.util.module_from_spec(SPEC)
assert SPEC and SPEC.loader
SPEC.loader.exec_module(renderer)


class LocalSubtitleRenderTest(unittest.TestCase):
    def test_scene_mask_is_independent_from_top_title(self):
        tpl = renderer.TEMPLATES["jianjie_huangbai"]
        self.assertTrue(tpl["scene_mask"])

        mask = renderer._build_scene_mask_overlay(540, 960, tpl)
        alpha = mask.getchannel("A")
        self.assertGreater(alpha.getpixel((270, 0)), 180)
        self.assertEqual(alpha.getpixel((270, 480)), 0)
        self.assertGreater(alpha.getpixel((270, 959)), 180)

        # 开拍真实导出是四周暗、人物中心透亮的径向聚光，不是整行等深。
        self.assertGreater(alpha.getpixel((0, 400)), 55)
        self.assertLess(alpha.getpixel((0, 400)), 110)
        self.assertGreater(alpha.getpixel((539, 400)), 55)
        self.assertLess(alpha.getpixel((539, 400)), 110)
        self.assertLess(alpha.getpixel((270, 400)), 25)

        # TOP 字幕层只负责标题；即使标题为空，也不能偷偷返回镜头蒙版。
        self.assertIsNone(renderer._build_top_title_overlay(540, 960, tpl, ""))

    def test_scene_mask_matches_target_corner_spotlight_range(self):
        tpl = renderer.TEMPLATES["jianjie_huangbai"]
        alpha = renderer._build_scene_mask_overlay(540, 960, tpl).getchannel("A")

        # 真实导出在人物腰部高度仅轻压两侧，不能把整条侧边压成同样的黑墙。
        self.assertGreaterEqual(alpha.getpixel((0, 432)), 55)
        self.assertLessEqual(alpha.getpixel((0, 432)), 100)
        self.assertLessEqual(alpha.getpixel((270, 432)), 20)

        # 上下中点已经明显变暗，四个角则接近全黑，形成更大的椭圆聚光范围。
        self.assertGreaterEqual(alpha.getpixel((270, 144)), 65)
        self.assertLessEqual(alpha.getpixel((270, 144)), 105)
        self.assertGreaterEqual(alpha.getpixel((270, 864)), 180)
        for point in ((0, 29), (539, 29), (0, 931), (539, 931)):
            self.assertGreaterEqual(alpha.getpixel(point), 235)

    def test_top_title_layer_does_not_darkent_full_frame_edges(self):
        tpl = renderer.TEMPLATES["jianjie_huangbai"]
        title = renderer._build_top_title_overlay(540, 960, tpl, "先解决问题\n再谈自己的产品")
        self.assertIsNotNone(title)
        alpha = title.getchannel("A")
        self.assertEqual(alpha.getpixel((270, 0)), 0)
        self.assertEqual(alpha.getpixel((270, 959)), 0)

    def test_title_and_caption_have_separate_typography(self):
        tpl = renderer.TEMPLATES["jianjie_huangbai"]
        self.assertFalse(tpl["title_band"])
        self.assertNotEqual(tpl["title_font_style"], tpl["sub_font_style"])
        self.assertLessEqual(tpl["sub_italic_shear"], 0.08)
        self.assertLess(tpl["title_shadow_blur"], 3.0)
        self.assertLess(tpl["sub_shadow_blur"], 3.0)
        self.assertGreaterEqual(tpl["title_font_ratio"], 0.08)
        self.assertLessEqual(tpl["title_font_ratio"], 0.09)
        self.assertLessEqual(tpl["title_stroke_ratio"], 0.022)
        self.assertGreaterEqual(tpl["title_line_gap_ratio"], -0.08)
        self.assertLessEqual(tpl["title_line_gap_ratio"], 0.04)
        self.assertGreaterEqual(tpl["title_shadow_offset"][1], 5)
        self.assertGreaterEqual(tpl["sub_font_ratio"], 0.10)
        self.assertGreaterEqual(tpl["sub_y_ratio"], 0.68)
        self.assertLessEqual(tpl["sub_y_ratio"], 0.72)

        title = renderer._build_top_title_overlay(540, 960, tpl, "做生意先解决问题\n9步积累好口碑")
        self.assertEqual(title.getchannel("A").getpixel((20, 125)), 0)

    def test_scene_mask_transition_is_temporally_feathered(self):
        cues = [{"start": float(i), "end": float(i + 1), "text": str(i)} for i in range(9)]
        fade = 0.30

        # cue 0 关闭、cue 1 开启：边界不能一帧从 0 跳到 1。
        samples = [
            renderer._scene_mask_opacity_at_time(1.0 + i / 30.0, cues, fade)
            for i in range(10)
        ]
        self.assertAlmostEqual(samples[0], 0.0, places=5)
        self.assertGreater(samples[4], 0.0)
        self.assertLess(samples[4], 1.0)
        self.assertAlmostEqual(samples[-1], 1.0, places=5)
        self.assertLess(max(b - a for a, b in zip(samples, samples[1:])), 0.20)

        # cue 2 开启、cue 3 关闭同样要柔和淡出。
        falling = [
            renderer._scene_mask_opacity_at_time(3.0 + i / 30.0, cues, fade)
            for i in range(10)
        ]
        self.assertAlmostEqual(falling[0], 1.0, places=5)
        self.assertGreater(falling[4], 0.0)
        self.assertLess(falling[4], 1.0)
        self.assertAlmostEqual(falling[-1], 0.0, places=5)
        self.assertLess(max(a - b for a, b in zip(falling, falling[1:])), 0.20)

    def test_scene_mask_rhythm_matches_real_nine_cue_export(self):
        states = [renderer._scene_mask_enabled_for_cue(i, 9) for i in range(9)]
        self.assertEqual(states, [False, True, True, False, True, True, False, False, True])

    def test_caption_reveals_second_line_after_first_line(self):
        lines = ["先把客户的", "问题解决"]
        self.assertEqual(renderer._visible_caption_lines(lines, 0.10), ["先把客户的"])
        self.assertEqual(renderer._visible_caption_lines(lines, 0.72), lines)


    def test_every_free_template_renders_a_preview(self):
        import tempfile
        from PIL import Image
        self.assertGreaterEqual(len(renderer.TEMPLATES), 5)
        with tempfile.TemporaryDirectory() as d:
            for tid in renderer.TEMPLATES:
                out = Path(d) / f"{tid}.jpg"
                res = renderer.render_preview(tid, str(out))
                self.assertTrue(res["ok"])
                with Image.open(out) as im:
                    self.assertEqual(im.size, (360, 640))
        with self.assertRaises(ValueError):
            renderer.render_preview("not_a_template", "/tmp/x.jpg")

    def test_box_template_draws_box_behind_caption(self):
        tpl = renderer.TEMPLATES["heidi_baizi"]
        ov = renderer._build_cue_overlay(360, 640, tpl, "做生意要先理解客户", 0, 1.0)
        alpha = ov.getchannel("A")
        bbox = alpha.getbbox()
        self.assertIsNotNone(bbox)
        # A point inside the box but between glyph rows is still covered by the box.
        x = (bbox[0] + bbox[2]) // 2
        self.assertGreater(alpha.getpixel((bbox[0] + 3, (bbox[1] + bbox[3]) // 2)), 120)
        self.assertGreater(alpha.getpixel((x, bbox[1] + 2)), 120)

    def test_non_alternating_template_keeps_one_colour(self):
        tpl = renderer.TEMPLATES["zongyi_dahuang"]
        self.assertFalse(tpl["alternate_yellow"])
        a = renderer._build_cue_overlay(360, 640, tpl, "做生意要先理解客户", 0, 1.0)
        b = renderer._build_cue_overlay(360, 640, tpl, "做生意要先理解客户", 2, 1.0)
        self.assertEqual(a.tobytes(), b.tobytes())


if __name__ == "__main__":
    unittest.main()
