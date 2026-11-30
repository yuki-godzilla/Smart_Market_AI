"""Opt-in real-Streamlit user journeys spanning every primary SMAI screen."""

from __future__ import annotations

import os
import re
from pathlib import Path

import pytest

playwright = pytest.importorskip("playwright.sync_api")


def _assert_healthy_page(page) -> None:
    dimensions = page.locator("body").evaluate(
        "(element) => ({scrollWidth: element.scrollWidth, clientWidth: element.clientWidth})"
    )
    assert dimensions["scrollWidth"] <= dimensions["clientWidth"] + 2
    assert page.locator('[data-testid="stException"], .stException').count() == 0


def _start_default_user(page) -> None:
    profile_picker = page.get_by_text("どのユーザーで使いますか？", exact=True)
    try:
        profile_picker.wait_for(state="visible", timeout=10_000)
    except playwright.TimeoutError:
        return
    page.locator('a.smai-profile-link[aria-label="SMAIデフォルトを選択"]:visible').first.click()
    page.locator('.smai-profile-card[data-selected="true"]').first.wait_for(
        state="visible", timeout=30_000
    )
    page.locator("a#smai-profile-start:visible").click()
    page.get_by_role("heading", name="銘柄コックピット", exact=True).wait_for(
        state="visible", timeout=60_000
    )


def _navigate(page, label: str, expected_text: str) -> None:
    sidebar_control = page.locator('[data-testid="stSidebarCollapsedControl"] button')
    if sidebar_control.count() and sidebar_control.is_visible():
        sidebar_control.click()
        page.wait_for_timeout(400)
    sidebar = page.locator('section[data-testid="stSidebar"]')
    sidebar.get_by_role("button", name=label, exact=True).click()
    page.get_by_text(expected_text, exact=True).first.wait_for(state="visible", timeout=60_000)
    sidebar_close = page.locator('[data-testid="stSidebarCollapseButton"] button')
    if sidebar_close.count() and sidebar_close.is_visible():
        sidebar_close.click()
    page.wait_for_timeout(500)
    _assert_healthy_page(page)


def _load_mock_cockpit(page) -> None:
    provider = page.get_by_label("データ取得元")
    provider.wait_for(state="visible", timeout=60_000)
    provider.click()
    page.get_by_role("option", name="mock", exact=True).click()
    page.get_by_label("キーワード").fill("7203.T")
    page.get_by_label("キーワード").press("Enter")
    page.get_by_label("銘柄").click()
    page.get_by_role("option", name="7203.T", exact=False).click()
    page.get_by_role("button", name="データを取得", exact=True).click()
    page.get_by_text("01 総合評価", exact=True).wait_for(state="visible", timeout=120_000)
    _assert_healthy_page(page)


@pytest.mark.skipif(
    os.getenv("SMAI_RUN_UI_USER_PATH_SMOKE") != "1",
    reason="Set SMAI_RUN_UI_USER_PATH_SMOKE=1 with Streamlit running to enable.",
)
def test_path_1_confirm_symbol_then_review_watchlist_rebalance_and_settings(tmp_path: Path) -> None:
    """Confirm a symbol, retain it for this session, then review allocation and data settings."""

    base_url = os.getenv("SMAI_STREAMLIT_URL", "http://127.0.0.1:8501")
    with playwright.sync_playwright() as runtime:
        browser = runtime.chromium.launch(headless=True)
        try:
            page = browser.new_page(viewport={"width": 1366, "height": 768})
            page.goto(base_url, wait_until="networkidle", timeout=120_000)
            _start_default_user(page)
            _load_mock_cockpit(page)

            favorite = page.get_by_role("button", name=re.compile("お気に入り"))
            favorite.first.wait_for(state="visible", timeout=30_000)
            if "追加" in favorite.first.inner_text():
                favorite.first.click()
                page.get_by_role("button", name="★ お気に入り中", exact=True).wait_for(
                    state="visible", timeout=30_000
                )

            _navigate(page, "Myウォッチリスト", "Myウォッチリスト")
            page.get_by_text("7203.T", exact=False).first.wait_for(state="visible", timeout=30_000)

            _navigate(page, "リバランス", "リバランス")
            page.get_by_role("button", name="売買案を作成", exact=True).click()
            page.get_by_text("サマリー", exact=True).wait_for(state="visible", timeout=30_000)
            page.get_by_role("heading", name="売買案", exact=True).first.wait_for(
                state="visible", timeout=30_000
            )
            page.get_by_text(
                "目標との差から計算した案です。注文は実行しません。",
                exact=True,
            ).first.wait_for(state="visible", timeout=30_000)

            _navigate(page, "設定 / データ情報", "設定 / データ情報")
            page.get_by_text("サンプル銘柄", exact=True).wait_for(state="visible", timeout=30_000)
            _assert_healthy_page(page)
            page.screenshot(path=str(tmp_path / "path_1_settings_pc.png"), full_page=False)
        finally:
            browser.close()


@pytest.mark.skipif(
    os.getenv("SMAI_RUN_UI_USER_PATH_SMOKE") != "1",
    reason="Set SMAI_RUN_UI_USER_PATH_SMOKE=1 with Streamlit running to enable.",
)
def test_path_2_scan_market_then_open_symbol_and_compare_ranking_conditions(tmp_path: Path) -> None:
    """Scan market material, open a related symbol, then inspect ranking controls/history."""

    base_url = os.getenv("SMAI_STREAMLIT_URL", "http://127.0.0.1:8501")
    with playwright.sync_playwright() as runtime:
        browser = runtime.chromium.launch(headless=True)
        try:
            page = browser.new_page(viewport={"width": 1366, "height": 768})
            page.goto(base_url, wait_until="networkidle", timeout=120_000)
            _start_default_user(page)

            _navigate(page, "投資レーダー", "投資レーダー")
            page.get_by_role("tab", name="ニュース一覧", exact=True).click()
            candidate_expander = page.get_by_text(re.compile(r"^確認候補（補助）・\d+件$"))
            candidate_expander.wait_for(state="visible", timeout=30_000)
            candidate_expander.click()
            candidate_link = page.locator("a.investment-radar-candidate-footer-item").first
            candidate_link.wait_for(state="visible", timeout=30_000)
            assert "smai_page=cockpit" in str(candidate_link.get_attribute("href"))
            with page.expect_popup() as popup_info:
                candidate_link.click()
            page = popup_info.value
            page.wait_for_load_state("networkidle", timeout=120_000)
            page.get_by_role("heading", name="銘柄コックピット", exact=True).wait_for(
                state="visible", timeout=60_000
            )

            _navigate(page, "銘柄ランキング", "銘柄ランキング")
            page.get_by_role("button", name="📚 ランキング履歴", exact=True).click()
            page.get_by_text("ランキング履歴", exact=True).wait_for(state="visible", timeout=30_000)
            page.get_by_role("button", name="← ランキングへ戻る", exact=True).click()
            page.get_by_text(
                "詳細条件・キーワードで候補を絞り込む",
                exact=True,
            ).click()
            country_filter_button = page.get_by_role("button", name="国・市場を選ぶ", exact=True)
            country_filter_button.wait_for(state="visible", timeout=120_000)
            country_filter_button.click()
            page.get_by_role("dialog").wait_for(state="visible", timeout=30_000)
            page.get_by_role("button", name="キャンセル", exact=True).last.click()
            _assert_healthy_page(page)
            page.screenshot(path=str(tmp_path / "path_2_ranking_pc.png"), full_page=False)
        finally:
            browser.close()


@pytest.mark.skipif(
    os.getenv("SMAI_RUN_UI_USER_PATH_SMOKE") != "1",
    reason="Set SMAI_RUN_UI_USER_PATH_SMOKE=1 with Streamlit running to enable.",
)
@pytest.mark.parametrize(("width", "height"), [(1366, 768), (820, 1180), (390, 844)])
def test_path_3_ask_assistant_and_keep_the_composer_usable(
    width: int, height: int, tmp_path: Path
) -> None:
    """Send a concise assistance request and retain a usable, non-overflowing chat surface."""

    base_url = os.getenv("SMAI_STREAMLIT_URL", "http://127.0.0.1:8501")
    with playwright.sync_playwright() as runtime:
        browser = runtime.chromium.launch(headless=True)
        try:
            page = browser.new_page(viewport={"width": width, "height": height})
            page.goto(base_url, wait_until="networkidle", timeout=120_000)
            _start_default_user(page)

            _navigate(page, "SMAIアシスタント", "SMAIアシスタント")
            prompt = (
                "SMAIの使い方として、銘柄コックピット・銘柄ランキング・投資レーダーを"
                "どう使い分けますか？"
            )
            composer = page.get_by_placeholder(
                "価格・予測・ニュース・根拠資料について確認したいことを入力..."
            )
            composer.fill(prompt)
            page.get_by_role("button", name="送信", exact=True).click()
            page.get_by_text(prompt, exact=True).wait_for(state="visible", timeout=30_000)
            assistant_turn = page.locator(".smai-copilot-message-row--assistant").last
            assistant_turn.wait_for(state="visible", timeout=120_000)
            assistant_turn.get_by_text("銘柄コックピット", exact=False).wait_for(
                state="visible", timeout=120_000
            )
            assistant_body = assistant_turn.inner_text()
            assert "銘柄コックピット" in assistant_body
            assert "銘柄ランキング" in assistant_body
            assert "投資レーダー" in assistant_body
            composer.wait_for(state="visible", timeout=30_000)
            page.wait_for_function(
                """() => {
                    const last = document.querySelector('#smai-copilot-latest[data-status="complete"]');
                    const bar = document.querySelector('.smai-copilot-composer-toolbar')
                        ?.closest('[data-testid="stHorizontalBlock"]');
                    if (!last || !bar) return false;
                    const end = last.getBoundingClientRect().bottom;
                    return end > 0 && end <= bar.getBoundingClientRect().top + 2;
                }""",
                timeout=15_000,
            )

            composer.fill("ニュースを更新して")
            page.get_by_role("button", name="送信", exact=True).click()
            confirm = page.get_by_role("button", name="ニュースを更新する前に確認", exact=True)
            confirm.click(timeout=30_000)
            page.get_by_role("button", name="ニュースを更新", exact=True).wait_for(state="visible")
            page.get_by_role("button", name="キャンセル", exact=True).click()
            page.get_by_text("ニュース更新をキャンセルしました", exact=True).first.wait_for(
                state="visible", timeout=30_000
            )
            assert page.get_by_role("button", name="ニュースを更新", exact=True).count() == 0
            _assert_healthy_page(page)
            page.screenshot(path=str(tmp_path / f"assistant-{width}.png"))
        finally:
            browser.close()
