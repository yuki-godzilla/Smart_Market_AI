from __future__ import annotations

import html
from collections.abc import Mapping

import streamlit as st
import streamlit.components.v1 as components

_CHAT_LAYOUT_SCRIPT = """<script>
const parentWindow = window.parent;
const doc = parentWindow.document;
const main = doc.querySelector('section.stAppViewMain, [data-testid="stMain"]');
if (main) {
    let composer;
    let previousTurn = main.dataset.smaiLastTurn;
    let previousActions = main.dataset.smaiLastActions;
    let following = main.dataset.smaiFollowLatest === 'true';
    let userScrollUntil = 0;
    let frame = 0;
    const resize = new ResizeObserver(schedule);
    const changes = new MutationObserver(schedule);

    function schedule() {
        if (!frame) frame = parentWindow.requestAnimationFrame(update);
    }

    function update() {
        frame = 0;
        const nextComposer = main.querySelector('.smai-copilot-composer-toolbar')
            ?.closest('[data-testid="stHorizontalBlock"]');
        if (!nextComposer) return;
        if (composer !== nextComposer) {
            if (composer) resize.unobserve(composer);
            composer = nextComposer;
            resize.observe(composer);
        }

        const bounds = main.getBoundingClientRect();
        main.style.setProperty('--smai-copilot-main-left', `${bounds.left}px`);
        main.style.setProperty('--smai-copilot-main-right',
            `${Math.max(0, doc.documentElement.clientWidth - bounds.right)}px`);
        main.style.setProperty('--smai-copilot-composer-height',
            `${composer.getBoundingClientRect().height}px`);

        const latest = doc.getElementById('smai-copilot-latest');
        const turn = latest?.dataset.turn || '';
        const status = latest?.dataset.status || '';
        const newTurn = turn && turn !== previousTurn;
        const actionsEnd = doc.getElementById('smai-copilot-actions-end');
        const actions = actionsEnd?.dataset.actions || '';
        const changedActions = actions && actions !== previousActions;
        previousTurn = main.dataset.smaiLastTurn = turn;
        previousActions = main.dataset.smaiLastActions = actions;
        if (newTurn || changedActions) {
            following = true;
            main.dataset.smaiFollowLatest = 'true';
            userScrollUntil = 0;
        }
        if (!latest || !following) return;
        const target = status !== 'pending' && actionsEnd ? actionsEnd : latest;
        const visibleBottom = composer.getBoundingClientRect().top - 12;
        const offset = target.getBoundingClientRect().bottom - visibleBottom;
        if (offset > 1) main.scrollTop += offset;
    }

    function trackScrollIntent(event) {
        if (event.type === 'keydown' &&
            !['PageUp', 'PageDown', 'Home', 'End', 'ArrowUp', 'ArrowDown'].includes(event.key)) return;
        userScrollUntil = parentWindow.performance.now() + 1000;
    }

    function trackScroll() {
        const latest = doc.getElementById('smai-copilot-latest');
        if (latest && composer && parentWindow.performance.now() <= userScrollUntil) {
            following = latest.getBoundingClientRect().bottom <=
                composer.getBoundingClientRect().top + 100;
            main.dataset.smaiFollowLatest = String(following);
        }
        if (following) schedule();
    }

    resize.observe(main);
    if (main.firstElementChild) resize.observe(main.firstElementChild);
    changes.observe(main, {childList: true, subtree: true,
        attributes: true, attributeFilter: ['data-turn', 'data-status', 'data-actions']});
    const scrollInputs = ['wheel', 'touchmove', 'keydown', 'pointerdown'];
    for (const input of scrollInputs) main.addEventListener(input, trackScrollIntent, {passive: true});
    main.addEventListener('scroll', trackScroll, {passive: true});
    parentWindow.addEventListener('resize', schedule);
    schedule();
    window.addEventListener('pagehide', () => {
        changes.disconnect();
        resize.disconnect();
        for (const input of scrollInputs) main.removeEventListener(input, trackScrollIntent);
        main.removeEventListener('scroll', trackScroll);
        parentWindow.removeEventListener('resize', schedule);
        parentWindow.cancelAnimationFrame(frame);
    }, {once: true});
}
</script>"""


def mount_chat_layout() -> None:
    components.html(_CHAT_LAYOUT_SCRIPT, height=0)


def chat_scroll_marker(turn: Mapping[str, str], *, streaming: bool = False) -> str:
    turn_id = html.escape(turn.get("turn_id", ""), quote=True)
    status = html.escape("pending" if streaming else turn.get("status", ""), quote=True)
    return f'<div id="smai-copilot-latest" data-turn="{turn_id}" data-status="{status}"></div>'


def render_chat_actions_scroll_marker(turn: Mapping[str, str], *, confirming: bool) -> None:
    workflow = turn.get("assistant_workflow_session", "")
    result = turn.get("assistant_action_results", "")
    key = hash((turn.get("turn_id"), workflow, result, confirming)) if workflow or result else ""
    st.markdown(
        f'<div id="smai-copilot-actions-end" data-actions="{key}"></div>', unsafe_allow_html=True
    )
