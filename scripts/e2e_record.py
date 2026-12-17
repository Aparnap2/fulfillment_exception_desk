"""Playwright E2E walkthrough demonstrating proactive event-driven agentic workflow (no manual typing)."""

from pathlib import Path
import shutil
import uuid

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

        # 1. Operations Command Center -> Admin Diagnostics Trigger
        expect(page.get_by_role("heading", name="Operations Command Center")).to_be_visible()
        expect(page.get_by_text("FED-1001").first).to_be_visible()
        page.wait_for_timeout(2000)
        page.screenshot(path=str(MEDIA_DIR / "01-dashboard.png"), full_page=True)
        page.get_by_role("link", name="Diagnostics", exact=True).click()
        expect(page.get_by_role("heading", name="Environment & Diagnostics")).to_be_visible()
        page.get_by_role("button", name="Trigger Synthetic Complaint (ORD-10482)").click()
        page.wait_for_timeout(2500)

        # 2. Investigation Workspace auto-navigated after proactive complaint.received event
        expect(page.get_by_role("heading", name="ORD-10482")).to_be_visible(timeout=120000)
        expect(page.get_by_text("Investigation Agent (LangGraph)")).to_be_visible()
        expect(page.get_by_text("llm_agent").or_(page.get_by_text("deterministic_fallback")).first).to_be_visible()
        expect(page.get_by_text("Live Agent Event Stream").first).to_be_visible()
        page.wait_for_timeout(2500)
        page.screenshot(path=str(MEDIA_DIR / "03-case-detail-ord10482.png"), full_page=True)

        # 2b. Human Approval Center
        page.get_by_role("link", name="Approval Center", exact=True).click()
        expect(page.get_by_role("heading", name="Human Approval Center")).to_be_visible()
        page.wait_for_timeout(1500)
        page.screenshot(path=str(MEDIA_DIR / "13-approval-center.png"), full_page=True)

        # 3. Exceptions list
        page.get_by_role("link", name="Exceptions", exact=True).click()
        expect(page.get_by_role("heading", name="Exceptions")).to_be_visible()
        page.get_by_label("Search cases").fill("ORD-10482")
        expect(page.get_by_text("Maya Lin").first).to_be_visible()
        page.wait_for_timeout(1500)
        page.screenshot(path=str(MEDIA_DIR / "02-cases-list.png"), full_page=True)
        page.get_by_role("link", name="FED-1001").first.click()
        expect(page.get_by_role("heading", name="ORD-10482")).to_be_visible()

        # 5. Simulate incoming warehouse.evidence_received webhook -> auto-resumes paused AgentRun
        csrf = page.evaluate(
            "document.cookie.split('; ').find(r => r.startsWith('fed_csrf='))?.split('=')[1] || ''"
        )
        case_id = page.url.rstrip("/").split("/")[-1]
        page.evaluate(
            """async ({ csrf, evtId, extId, corrId, caseId }) => {
                await fetch('/api/v1/events/ingest', {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': csrf },
                    credentials: 'include',
                    body: JSON.stringify({
                        event_id: evtId,
                        event_type: 'warehouse.evidence_received',
                        schema_version: 1,
                        tenant_id: '00000000-0000-0000-0000-000000000001',
                        source: '3pl_webhook',
                        external_event_id: extId,
                        occurred_at: new Date().toISOString(),
                        correlation_id: corrId,
                        payload: {
                            case_id: caseId,
                            description: '3PL scale weight 0.82 lb confirms only 1 Linen Shirt was packed.'
                        }
                    })
                });
            }""",
            {
                "csrf": csrf,
                "evtId": str(uuid.uuid4()),
                "extId": f"e2e-wh-{uuid.uuid4().hex[:8]}",
                "corrId": str(uuid.uuid4()),
                "caseId": case_id,
            },
        )
        page.reload(wait_until="networkidle")
        expect(page.get_by_text("3PL scale weight 0.82 lb").first).to_be_visible()
        page.wait_for_timeout(2500)
        page.screenshot(path=str(MEDIA_DIR / "04-warehouse-followup.png"), full_page=True)

        # 6. CSV Imports & Integrations
        page.get_by_role("link", name="CSV Imports").click()
        expect(page.get_by_role("heading", name="CSV Imports")).to_be_visible()
        page.wait_for_timeout(1500)
        page.screenshot(path=str(MEDIA_DIR / "05-csv-imports.png"), full_page=True)

        page.get_by_role("link", name="Integrations").click()
        expect(page.get_by_role("heading", name="Integrations")).to_be_visible()
        expect(page.get_by_text("Endpoint verified").first).to_be_visible()
        page.wait_for_timeout(1500)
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
    print("Proactive agentic E2E screenshots and recording saved to docs/media/")


if __name__ == "__main__":
    main()
