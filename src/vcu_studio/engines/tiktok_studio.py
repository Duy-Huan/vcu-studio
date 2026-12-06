"""Post to TikTok through TikTok Studio's web page with the account's cookies (Playwright, headless chromium).

The `tiktok-uploader` library stopped working when Studio changed its page, so this drives the page that exists today:
choose the file, wait for "Uploaded", write the description, pick who can see it, open "Show more" and switch on
"AI-generated content", press Post (Studio then opens the list of posts). Studio changes its page now and then: when a step cannot find its control the upload
fails loudly (never a silent success) and the caller writes a diagnostic."""

from __future__ import annotations

import importlib
from collections.abc import Callable
from pathlib import Path
from typing import Any

from vcu_studio.engines.tiktok_uploader import UploadError, UploadJob

UPLOAD_URL = "https://www.tiktok.com/tiktokstudio/upload?from=webapp"
VIEWPORT = {"width": 1400, "height": 1100}
VISIBILITY_LABEL = {"private": "Only you", "public": "Everyone"}
UPLOAD_WAIT_MS = 600_000
POST_WAIT_MS = 180_000
STEP_WAIT_MS = 30_000


def parse_cookies(path: Path) -> list[dict[str, Any]]:
    """Cookies of a Netscape cookies.txt (what the browser extensions export) as Playwright cookies."""
    cookies: list[dict[str, Any]] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.removeprefix("#HttpOnly_")
        if not line.strip() or line.startswith("#"):
            continue
        parts = line.split("\t")
        if len(parts) >= 7:
            cookies.append(
                {
                    "name": parts[5],
                    "value": parts[6],
                    "domain": parts[0],
                    "path": parts[2],
                    "secure": parts[3] == "TRUE",
                }
            )
    return cookies


def click_if_visible(locator: Any, wait_ms: int = 2000) -> bool:
    """Click a pop-up button that may or may not be there."""
    try:
        if locator.is_visible(timeout=wait_ms):
            locator.click()
            return True
    except Exception:
        return False
    return False


class TiktokStudioBrowser:
    needs_cookies = True

    def __init__(self, loader: Callable[[str], Any] = importlib.import_module) -> None:
        self.loader = loader

    def upload(self, job: UploadJob) -> None:
        if job.schedule is not None:
            raise UploadError("scheduling is not supported by the browser flow")
        try:
            sync = self.loader("playwright.sync_api")
        except ImportError as exc:
            raise UploadError("playwright is not installed") from exc
        with sync.sync_playwright() as pw:
            browser = pw.chromium.launch(headless=True)
            try:
                context = browser.new_context(viewport=VIEWPORT)
                context.add_cookies(parse_cookies(job.cookies))
                self.post(context.new_page(), job)
            finally:
                browser.close()

    def post(self, page: Any, job: UploadJob) -> None:
        page.goto(UPLOAD_URL, wait_until="domcontentloaded", timeout=60_000)
        page.wait_for_timeout(5000)
        if "login" in page.url:
            raise UploadError("TikTok shows the login page: export the cookies again")
        page.set_input_files("input[type=file]", str(job.video))
        page.locator("text=/^Uploaded/").wait_for(timeout=UPLOAD_WAIT_MS)
        click_if_visible(page.get_by_role("button", name="Got it"), 10_000)  # the tutorial overlay blocks every click
        self.describe(page, job.description)
        self.pick_visibility(page, job.visibility)
        page.get_by_text("Show more").click(timeout=STEP_WAIT_MS)
        if job.ai_generated:
            self.label_as_ai(page)
        page.get_by_role("button", name="Post", exact=True).click(timeout=STEP_WAIT_MS)
        click_if_visible(page.get_by_role("button", name="Post now"), 5000)
        page.wait_for_url(
            "**/tiktokstudio/content**", timeout=POST_WAIT_MS
        )  # Studio shows the post list once it took it

    def describe(self, page: Any, description: str) -> None:
        """Type the description and check it: the editor sometimes swallows the first characters, so the text is read back."""
        editor = page.locator(".public-DraftEditor-content")
        for _ in range(3):
            click_if_visible(page.get_by_role("button", name="Got it"), 500)
            editor.click(timeout=STEP_WAIT_MS)
            page.keyboard.press("Control+A")
            page.keyboard.press("Backspace")
            page.wait_for_timeout(700)
            page.keyboard.insert_text(
                description + " "
            )  # one insert: typing key by key let the caret jump and scramble the text
            for _ in range(10):  # a busy machine makes the editor slow: give it up to 5 s to show the text
                page.wait_for_timeout(500)
                got = " ".join(editor.inner_text().split())
                if got == " ".join(description.split()):
                    return
        raise UploadError(f"the description did not come out as typed: wanted {description!r}, the editor has {got!r}")

    def pick_visibility(self, page: Any, visibility: str) -> None:
        if visibility == "public":
            return  # Studio starts at "Everyone"
        page.get_by_text("Everyone", exact=True).first.click(timeout=STEP_WAIT_MS)
        page.get_by_text(VISIBILITY_LABEL[visibility], exact=True).click(timeout=STEP_WAIT_MS)

    def label_as_ai(self, page: Any) -> None:
        switch = page.locator("[data-e2e=aigc_container] .Switch__content")
        if switch.get_attribute("aria-checked") != "true":
            switch.click(timeout=STEP_WAIT_MS)
            click_if_visible(page.get_by_role("button", name="Turn on"))
        if switch.get_attribute("aria-checked") != "true":
            raise UploadError("could not switch on the AI-generated content label")
