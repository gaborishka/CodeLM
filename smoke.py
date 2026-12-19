from pathlib import Path
from playwright.sync_api import sync_playwright

with sync_playwright() as runner:
    browser = runner.chromium.launch()
    for width, height in [(1280, 720), (390, 844)]:
        page = browser.new_page(viewport=dict(width=width, height=height))
        errors = []
        page.on("pageerror", lambda e: errors.append(e))
        page.goto(Path("demo.html").resolve().as_uri())
        page.evaluate("() => {" + Path("test.cjs").read_text() + "}")
        assert page.title() == "Passed all cues"
        assert not errors, errors
        page.close()
    browser.close()
