"""Playwright E2E walkthrough for V1.2 with human-readable pacing, login, LangGraph agent, AI summary, and Mockoon."""

from pathlib import Path
import shutil

from playwright.sync_api import expect, sync_playwright

MEDIA_DIR = Path("docs/media")
VIDEO_TMP_DIR = MEDIA_DIR / "_tmp_video"
BASE_URL = "http://127.0.0.1:5173"


def main() -> None:
    MEDIA_DIR.mkdir(parents=True, exist_ok=True)
    if VIDEO_TMP_DIR.exists():
        shutil.rmtree(VIDEO_TMP_DIR)
    VIDEO_TMP_DIR.mkdir(parents=True, exist_ok=True)

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True, slow_mo=450)
        context = browser.new_context(
            viewport={"width": 1440, "height": 900},
            record_video_dir=str(VIDEO_TMP_DIR),
            record_video_size={"width": 1280, "height": 800},
        )
        page = context.new_page()

        # 0. Login
        page.goto(BASE_URL, wait_until="networkidle")
        expect(page.get_by_role("button", name="Sign In")).to_be_visible()
        page.wait_for_timeout(1200)
        page.screenshot(path=str(MEDIA_DIR / "00-login.png"), full_page=True)
        page.get_by_role("button", name="Sign In").click()

        # 1. Dashboard
        expect(page.get_by_text("Operations Dashboard")).to_be_visible()
        expect(page.get_by_text("FED-1001").first).to_be_visible()
        page.wait_for_timeout(2200)
        page.screenshot(path=str(MEDIA_DIR / "01-dashboard.png"), full_page=True)

        # 2. Exceptions list + search ORD-10482
        page.get_by_role("link", name="Exceptions", exact=True).click()
        expect(page.get_by_role("heading", name="Exceptions")).to_be_visible()
        page.wait_for_timeout(1000)
        search_box = page.get_by_label("Search cases")
        search_box.click()
        search_box.press_sequentially("ORD-10482", delay=120)
        expect(page.get_by_text("Maya Lin").first).to_be_visible()
        page.wait_for_timeout(1800)
        page.screenshot(path=str(MEDIA_DIR / "02-cases-list.png"), full_page=True)

        # 3. Case Detail (ORD-10482 / FED-1001) + Run LangGraph Agent + AI Summary
        page.get_by_role("link", name="FED-1001").first.click()
        expect(page.get_by_role("heading", name="ORD-10482")).to_be_visible()
        expect(page.get_by_text("Linen Shirt — Blue / M").first).to_be_visible()
        page.wait_for_timeout(1500)
        page.get_by_role("button", name="Run Agent").first.click()
        page.wait_for_timeout(2500)
        page.get_by_role("button", name="AI Summary").first.click()
        page.wait_for_timeout(2200)
        page.screenshot(path=str(MEDIA_DIR / "03-case-detail-ord10482.png"), full_page=True)

        # 4. Scroll down & send Warehouse Follow-up via Mockoon
        fu_input = page.get_by_placeholder(
            "Ask 3PL for pack-station scan, scale weight, or bin count..."
        )
        fu_input.scroll_into_view_if_needed()
        page.wait_for_timeout(1000)
        fu_input.press_sequentially(
            "Please confirm carton weight and pack-station scan for ORD-10482.",
            delay=35,
        )
        page.wait_for_timeout(800)
        page.get_by_role("button", name="Send via Mockoon Adapter").click()
        page.wait_for_timeout(2000)
        expect(
            page.get_by_text(
                "Please confirm carton weight and pack-station scan for ORD-10482."
            ).first
        ).to_be_visible()
        page.screenshot(path=str(MEDIA_DIR / "04-warehouse-followup.png"), full_page=True)

        # 5. CSV Imports
        page.get_by_role("link", name="CSV Imports").click()
        expect(page.get_by_role("heading", name="CSV Imports")).to_be_visible()
        page.wait_for_timeout(1000)
        page.get_by_label("Orders CSV file").set_input_files("data/samples/orders_sample.csv")
        page.wait_for_timeout(800)
        page.get_by_role("button", name="Upload Orders CSV").click()
        expect(page.get_by_text("Latest Import Result (orders_csv)")).to_be_visible()
        page.wait_for_timeout(2000)
        page.screenshot(path=str(MEDIA_DIR / "05-csv-imports.png"), full_page=True)

        # 6. Integrations
        page.get_by_role("link", name="Integrations").click()
        expect(page.get_by_role("heading", name="Integrations")).to_be_visible()
        expect(page.get_by_text("Connected").first).to_be_visible()
        page.wait_for_timeout(2000)
        page.screenshot(path=str(MEDIA_DIR / "06-integrations.png"), full_page=True)

        video = page.video
        context.close()
        if video:
            src_video = Path(video.path())
            target_video = MEDIA_DIR / "e2e-walkthrough.webm"
            shutil.move(str(src_video), str(target_video))
        browser.close()

    if VIDEO_TMP_DIR.exists():
        shutil.rmtree(VIDEO_TMP_DIR)
    print("V1.2 E2E screenshots and human-paced recording saved to docs/media/")


if __name__ == "__main__":
    main()
