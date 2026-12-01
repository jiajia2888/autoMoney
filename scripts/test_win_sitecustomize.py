import asyncio
import importlib.util
import os
import subprocess
import sys
import unittest
from pathlib import Path

HOOK = Path(__file__).resolve().parent.parent / 'packaging' / 'windows' / 'sitecustomize.py'


class SiteCustomizeTests(unittest.TestCase):
    def test_patch_defaults_chromium_to_chrome_only(self):
        spec = importlib.util.spec_from_file_location('am_site', HOOK)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        seen = []

        class BT:
            def __init__(self, name): self.name = name
            async def launch(self, **kw): seen.append(kw)
            async def launch_persistent_context(self, **kw): seen.append(kw)
        mod._patch(BT)
        mod._patch(BT)  # idempotent
        asyncio.run(BT('chromium').launch(headless=True))
        asyncio.run(BT('chromium').launch_persistent_context(channel='msedge'))
        asyncio.run(BT('chromium').launch(executablePath='x'))
        asyncio.run(BT('firefox').launch())
        self.assertEqual([k.get('channel') for k in seen], ['chrome', 'msedge', None, None])

    def test_hook_patches_real_playwright_lazily(self):
        code = ("import sys;sys.path.insert(0,%r);import sitecustomize;"
                "assert 'playwright' not in sys.modules;"
                "from playwright._impl._browser_type import BrowserType as B;"
                "print(getattr(B.launch,'_automoney',False))") % str(HOOK.parent)
        out = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True,
                             env={**os.environ, 'AUTOMONEY_FORCE_CHROME': '1'})
        if 'No module named' in out.stderr:
            self.skipTest('playwright not installed')
        self.assertEqual(out.stdout.strip(), 'True', out.stderr)


if __name__ == '__main__':
    unittest.main()
