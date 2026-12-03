"""Read-only UI smoke against a running workbench; no platform requests."""
import asyncio
import json
import os
from pathlib import Path

from playwright.async_api import async_playwright


async def main():
    output = Path("test-results/douyin")
    output.mkdir(parents=True, exist_ok=True)
    errors = []
    async with async_playwright() as p:
        executable = os.getenv("DOUYIN_BROWSER_EXECUTABLE", "C:/Program Files/Google/Chrome/Application/chrome.exe")
        browser = await p.chromium.launch(headless=True, executable_path=executable)
        page = await browser.new_page(viewport={"width":1440,"height":1000})
        page.on("pageerror", lambda error: errors.append(str(error)))
        await page.goto(os.getenv("DOUYIN_SMOKE_URL", "http://127.0.0.1:8768/douyin"))
        await page.wait_for_function("document.querySelector('#updated-at').textContent.includes('最近更新')")
        await page.screenshot(path=str(output / "tasks.png"), full_page=True)
        await page.locator("#main-create").click()
        await page.locator("#task-kind").select_option("url")
        assert await page.locator("#max-videos").is_disabled()
        await page.screenshot(path=str(output / "new-task.png"), full_page=True)
        await page.locator('[data-close="task-dialog"]').first.click()
        await page.locator('[data-page="accounts"]').click()
        await page.wait_for_function("!document.querySelector('#accounts-page').hidden")
        await page.screenshot(path=str(output / "accounts.png"), full_page=True)
        for tab in ("videos", "comments"):
            await page.locator(f'[data-page="{tab}"]').click()
            await page.wait_for_function(f"!document.querySelector('#{tab}-page').hidden")
        await page.set_viewport_size({"width":390,"height":844})
        await page.screenshot(path=str(output / "mobile.png"), full_page=True)
        assert not await page.evaluate("document.documentElement.scrollWidth > innerWidth")
        await browser.close()
    assert not errors, errors
    print(json.dumps({"passed":True, "page_errors":errors, "screenshots":str(output.resolve())}))


if __name__ == "__main__":
    asyncio.run(main())
