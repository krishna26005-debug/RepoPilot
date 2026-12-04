"""Capture screenshots of the running dashboard (requires `pip install playwright` + `playwright install chromium`).

Usage:  python scripts/capture_screenshots.py [--url http://localhost:8501] [--out reports/screenshots]
Screenshots are taken from the live application only.
"""

import argparse
from pathlib import Path

from playwright.sync_api import sync_playwright

PAGES = [("overview", ""), ("investigate", "investigate"), ("benchmark", "benchmark"), ("real_world", "real_world"),
         ("methodology", "methodology")]
# Streamlit renders Python exceptions inside the page, not as browser errors, so look for them explicitly.
APP_ERROR = "[data-testid='stException'], [data-testid='stAlertContentError']"


MIN_PAGE_CHARS = 400  # a rendered page has far more text than this; less means it was captured mid-load


def main_text_len(page) -> int:
    return page.evaluate("() => { const m = document.querySelector('[data-testid=\"stMain\"]'); "
                         "return m ? m.innerText.length : 0; }")


def wait_ready(page, width=1440):
    page.wait_for_selector("[data-testid='stApp']", timeout=60_000)
    # The status widget is absent both before a script run starts and after it ends, so it alone is not enough:
    # wait until the page has real content and its text and height stop changing.
    page.wait_for_function(f"() => {{ const m = document.querySelector('[data-testid=\"stMain\"]'); "
                           f"return m && m.innerText.length > {MIN_PAGE_CHARS}; }}", timeout=120_000)
    last, stable = None, 0
    for _ in range(120):
        page.wait_for_timeout(500)
        busy = page.locator("[data-testid='stStatusWidget']").count()
        sig = page.evaluate("() => { const m = document.querySelector('[data-testid=\"stMain\"]'); "
                            "return m.innerText.length + ':' + m.scrollHeight; }")
        stable = stable + 1 if (sig == last and not busy) else 0
        last = sig
        if stable >= 6:  # unchanged for 3 s
            break
    page.wait_for_timeout(1000)  # let charts finish their entry animation
    # Streamlit scrolls an inner container, so grow the viewport to the content height for a full capture.
    h = page.evaluate("() => { const m = document.querySelector('[data-testid=\"stMain\"]'); "
                      "return m ? m.scrollHeight : document.body.scrollHeight; }")
    page.set_viewport_size({"width": width, "height": min(max(int(h) + 40, 900), 9000)})
    page.wait_for_timeout(1200)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", default="http://localhost:8501")
    ap.add_argument("--out", default="reports/screenshots")
    ap.add_argument("--width", type=int, default=1440)
    args = ap.parse_args()
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": args.width, "height": 900}, device_scale_factor=1)
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        for name, path in PAGES:
            page.goto(f"{args.url}/{path}")
            wait_ready(page)
            if page.locator(APP_ERROR).count():
                errors.append(f"{name}: app error rendered in page")
            # a deep link must still run app.py (theme, sidebar, mode badge), not the page file on its own
            if "RepoPilot" not in page.inner_text("[data-testid='stSidebar']"):
                errors.append(f"{name}: app shell (sidebar) missing on deep link")
            if main_text_len(page) < MIN_PAGE_CHARS:
                errors.append(f"{name}: page content missing (captured before it rendered)")
            page.screenshot(path=str(out / f"{name}.png"), full_page=True)
            print("saved", out / f"{name}.png")
            if name == "real_world":  # README-sized summary: header, KPIs and both charts
                box = page.evaluate("() => { const e = [...document.querySelectorAll('.rp-section')].find("
                                    "x => x.innerText.startsWith('By project')); return e ? e.getBoundingClientRect().top : 0; }")
                if box:
                    page.screenshot(path=str(out / "real_world_summary.png"),
                                    clip={"x": 0, "y": 0, "width": args.width, "height": int(box) - 10})
                    print("saved", out / "real_world_summary.png")
        # run view tabs on the investigation page
        page.goto(f"{args.url}/investigate")
        wait_ready(page)
        for tab in ["Code & context", "Patch & tests", "Run trace"]:
            page.set_viewport_size({"width": args.width, "height": 900})
            page.get_by_role("tab", name=tab).click()
            page.wait_for_timeout(1500)
            h = page.evaluate("() => document.querySelector('[data-testid=\"stMain\"]').scrollHeight")
            page.set_viewport_size({"width": args.width, "height": min(int(h) + 40, 9000)})
            page.wait_for_timeout(1000)
            fname = out / f"investigate_{tab.split()[0].lower()}.png"
            page.screenshot(path=str(fname), full_page=True)
            print("saved", fname)
        page.set_viewport_size({"width": 420, "height": 900})
        page.goto(f"{args.url}/")
        wait_ready(page, width=420)
        page.screenshot(path=str(out / "overview_mobile.png"), full_page=True)
        print("saved", out / "overview_mobile.png")
        browser.close()
        print("page errors:", errors or "none")
        if errors:
            raise SystemExit(1)


if __name__ == "__main__":
    main()
