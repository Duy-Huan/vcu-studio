from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest.mock import MagicMock

import pytest

from vcu_studio.engines import tiktok_studio as ts
from vcu_studio.engines.tiktok_uploader import UploadError, UploadJob


def job(tmp_path: Path, **over: Any) -> UploadJob:
    cookies = tmp_path / "c.txt"
    cookies.write_text(
        "# Netscape HTTP Cookie File\n"
        ".tiktok.com\tTRUE\t/\tTRUE\t0\tsessionid\tabc\n"
        "#HttpOnly_.tiktok.com\tTRUE\t/\tFALSE\t0\tsid_tt\tdef\n"
        "\n"
        "bad line\n"
    )
    base = dict(
        video=tmp_path / "v.mp4",
        description="d #a",
        cookies=cookies,
        visibility="private",
        schedule=None,
        ai_generated=True,
    )
    return UploadJob(**{**base, **over})


def test_cookies_are_read_from_a_netscape_file(tmp_path: Path) -> None:
    got = ts.parse_cookies(job(tmp_path).cookies)
    assert [(c["name"], c["value"], c["secure"]) for c in got] == [("sessionid", "abc", True), ("sid_tt", "def", False)]


def make_page(
    *, ai_on_after_click: bool = True, popups: bool = True, url: str = "https://www.tiktok.com/tiktokstudio/upload"
) -> MagicMock:
    page = MagicMock()
    page.url = url
    states = ["false", "true" if ai_on_after_click else "false"]
    switch = MagicMock()
    switch.get_attribute.side_effect = lambda *_: states[0] if not switch.click.called else states[1]
    editor = MagicMock()
    editor.inner_text.return_value = "d #a"
    page.locator.side_effect = lambda sel, **k: switch if "aigc" in sel else editor
    page.get_by_role.return_value.is_visible.return_value = popups
    return page


def test_a_private_post_fills_the_form_and_switches_the_ai_label_on(tmp_path: Path) -> None:
    page = make_page()
    ts.TiktokStudioBrowser().post(page, job(tmp_path))
    page.set_input_files.assert_called_once_with("input[type=file]", str(tmp_path / "v.mp4"))
    page.keyboard.insert_text.assert_called_with("d #a ")
    texts = [c.args[0] for c in page.get_by_text.call_args_list]
    assert texts == ["Everyone", "Only you", "Show more"]
    page.wait_for_url.assert_called_once()


def test_a_public_post_leaves_the_visibility_alone_and_can_skip_the_label(tmp_path: Path) -> None:
    page = make_page(popups=False)
    ts.TiktokStudioBrowser().post(page, job(tmp_path, visibility="public", ai_generated=False))
    assert [c.args[0] for c in page.get_by_text.call_args_list] == ["Show more"]
    page.get_by_role.return_value.click.assert_called_once()  # only the Post button: no pop-up was shown


def test_failures_are_loud(tmp_path: Path) -> None:
    with pytest.raises(UploadError, match="login"):
        ts.TiktokStudioBrowser().post(make_page(url="https://www.tiktok.com/login"), job(tmp_path))
    with pytest.raises(UploadError, match="AI-generated"):
        ts.TiktokStudioBrowser().post(make_page(ai_on_after_click=False), job(tmp_path))


def test_click_if_visible_survives_a_missing_control() -> None:
    gone = MagicMock()
    gone.is_visible.side_effect = RuntimeError("detached")
    assert ts.click_if_visible(gone) is False
    hidden = MagicMock()
    hidden.is_visible.return_value = False
    assert ts.click_if_visible(hidden) is False


def test_upload_runs_a_headless_browser_and_always_closes_it(tmp_path: Path) -> None:
    pw = MagicMock()
    browser = pw.chromium.launch.return_value
    sync = SimpleNamespace(sync_playwright=lambda: MagicMock(__enter__=lambda s: pw, __exit__=lambda *a: None))
    backend = ts.TiktokStudioBrowser(lambda name: sync)
    backend.post = MagicMock(side_effect=UploadError("boom"))  # type: ignore[method-assign]
    with pytest.raises(UploadError, match="boom"):
        backend.upload(job(tmp_path))
    browser.close.assert_called_once()
    pw.chromium.launch.assert_called_once_with(headless=True)
    browser.new_context.return_value.add_cookies.assert_called_once()
    with pytest.raises(UploadError, match="scheduling"):
        backend.upload(job(tmp_path, schedule=__import__("datetime").datetime.now()))

    def missing(name: str) -> object:
        raise ImportError(name)

    with pytest.raises(UploadError, match="playwright"):
        ts.TiktokStudioBrowser(missing).upload(job(tmp_path))


def test_an_already_switched_on_label_is_left_alone() -> None:
    page = MagicMock()
    page.locator.return_value.get_attribute.return_value = "true"
    ts.TiktokStudioBrowser().label_as_ai(page)
    page.locator.return_value.click.assert_not_called()


def test_the_description_is_read_back_and_retyped_when_the_editor_ate_characters() -> None:
    page = MagicMock()
    editor = page.locator.return_value
    editor.inner_text.side_effect = ["ed #a"] * 10 + ["d #a "]
    ts.TiktokStudioBrowser().describe(page, "d #a")
    assert page.keyboard.insert_text.call_count == 2
    editor.inner_text.side_effect = None
    editor.inner_text.return_value = "x"
    with pytest.raises(UploadError, match="did not come out"):
        ts.TiktokStudioBrowser().describe(page, "d #a")
