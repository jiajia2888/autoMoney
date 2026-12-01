import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import local_subtitle_render as render  # noqa: E402
import superdir_auth_check as auth  # noqa: E402


class WindowsPathTests(unittest.TestCase):
    def test_font_falls_back_to_windows_system_font(self):
        with tempfile.TemporaryDirectory() as windir:
            fonts = Path(windir) / 'Fonts'
            fonts.mkdir()
            real = Path('/System/Library/Fonts/Supplemental/Songti.ttc')
            if not real.exists():
                self.skipTest('needs a real CJK font file to copy')
            (fonts / 'simsun.ttc').write_bytes(real.read_bytes())
            allowed = str(fonts / 'simsun.ttc')
            exists = os.path.exists
            with mock.patch.dict(os.environ, {'WINDIR': windir}), \
                    mock.patch('os.path.exists', lambda p: str(p) == allowed and exists(p)):
                for style in ('kaipai_title_song', 'songti_black', 'heiti_bold'):
                    font = render._pick_font(40, style)
                    if style == 'heiti_bold':
                        self.assertNotEqual(getattr(font, 'path', ''), allowed)  # sans never uses SimSun
                    else:
                        self.assertEqual(font.path, allowed)

    def test_superdir_profile_uses_appdata_on_windows(self):
        with mock.patch.object(sys, 'platform', 'win32'), \
                mock.patch.dict(os.environ, {'APPDATA': r'C:\Users\a\AppData\Roaming', 'SUPERDIR_PROFILE': ''}):
            p = auth.default_profile()
        self.assertEqual(p.parts[-5:], ('超级编导', 'Partitions', 'view', 'Local Storage', 'leveldb'))
        self.assertIn('Roaming', str(p))
        with mock.patch.dict(os.environ, {'SUPERDIR_PROFILE': '/x/leveldb'}):
            self.assertEqual(auth.default_profile(), Path('/x/leveldb'))


if __name__ == '__main__':
    unittest.main()
