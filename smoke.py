from pathlib import Path
import os
import sys
from playwright.sync_api import sync_playwright

with sync_playwright() as runner:
    browser = runner.chromium.launch(executable_path=os.getenv("CHROME_BIN"))
    for filename in sys.argv[1:] or ["demo.html"]:
        for width, height in [(1280, 720), (390, 844)]:
            page = browser.new_page(viewport=dict(width=width, height=height))
            errors = []
            page.on("pageerror", lambda e: errors.append(e))
            page.goto(Path(filename).resolve().as_uri())
            page.evaluate("() => {" + Path("test.cjs").read_text() + "}")
            assert page.title() == "Passed all cues"
            if page.evaluate("!!player"):
                page.evaluate("seek(0)")
                page.click("#play")
                page.wait_for_timeout(530)
                assert page.evaluate("player.currentTime>0 && !player.paused")
                page.click("#speech")
                assert page.evaluate("player.paused")
                page.click("#sound")
                assert page.evaluate("player.muted")
                page.evaluate("seek(total-.25);toggle()")
                page.wait_for_timeout(690)
                assert page.evaluate("player.ended && !active && layer==='checks'")
            assert not errors, errors
            page.close()
            print(filename, width, "passed")
    browser.close()
