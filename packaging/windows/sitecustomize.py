"""Windows package only (copied into runtime/python/Lib/site-packages).

autoMoney does not ship Playwright's own Chromium. Every Chromium launch that
names no channel/executable uses the Google Chrome installed on the PC instead,
the same browser the Douyin collector already uses. Patched lazily, only when a
script actually imports Playwright.
"""
import importlib.abc
import importlib.util
import os
import sys

TARGET = 'playwright._impl._browser_type'


def _utf8_stdio():
    """Belt and braces next to PYTHONUTF8=1: autoMoney reads helper output as UTF-8."""
    for name in ('stdout', 'stderr'):
        stream = getattr(sys, name, None)
        try:
            if stream is not None and (stream.encoding or '').lower().replace('-', '') != 'utf8':
                stream.reconfigure(encoding='utf-8', errors='replace')
        except Exception:
            pass


if sys.platform == 'win32':
    _utf8_stdio()


def _patch(cls):
    for name in ('launch', 'launch_persistent_context'):
        original = getattr(cls, name)
        if getattr(original, '_automoney', False):
            continue

        def make(original):
            async def wrapper(self, *args, **kwargs):
                if self.name == 'chromium' and not kwargs.get('channel') and not kwargs.get('executablePath'):
                    kwargs['channel'] = 'chrome'
                return await original(self, *args, **kwargs)
            wrapper._automoney = True
            return wrapper
        setattr(cls, name, make(original))


class _Finder(importlib.abc.MetaPathFinder):
    def find_spec(self, fullname, path, target=None):
        if fullname != TARGET:
            return None
        sys.meta_path.remove(self)
        try:
            spec = importlib.util.find_spec(fullname)
        finally:
            sys.meta_path.insert(0, self)
        if spec is None or spec.loader is None:
            return spec
        loader = spec.loader
        exec_module = loader.exec_module

        def patched(module):
            exec_module(module)
            _patch(module.BrowserType)
        loader.exec_module = patched
        return spec


if (sys.platform == 'win32' or os.environ.get('AUTOMONEY_FORCE_CHROME')) and not os.environ.get('AUTOMONEY_PLAYWRIGHT_BUNDLED'):
    sys.meta_path.insert(0, _Finder())
