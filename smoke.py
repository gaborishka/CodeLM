from pathlib import Path
from playwright.sync_api import sync_playwright

with sync_playwright() as runner:
    browser = runner.chromium.launch()
    page = browser.new_page()
    errors = []
    page.on("pageerror", lambda e: errors.append(e))
    page.goto(Path("demo.html").resolve().as_uri())
    page.click("#play")
    page.wait_for_timeout(250)
    page.click("#play")
    p = page.locator("progress").evaluate("el=>el.value")
    page.wait_for_timeout(160)
    assert p > 0 and page.locator("progress").evaluate("el=>el.value") == p
    page.click("#risk")
    assert page.locator(".lit").count()==2
    page.click("#ref")
    page.click("#map")
    assert page.locator("#panel").evaluate("el=>el.open")
    page.set_viewport_size({"width":375,"height":820})
    page.click("#back")
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    page.click("#next")
    assert not errors, errors
    browser.close()
