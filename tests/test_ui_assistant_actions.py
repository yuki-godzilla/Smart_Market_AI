import json
from datetime import UTC, datetime

import pytest

from backend.assistant import (
    AssistantActionResult,
    apply_action_result,
    build_assistant_context,
    build_deterministic_guided_workflow,
    get_assistant_action,
    start_session,
)
from ui.components.assistant_action_confirm import assistant_action_confirmation_html
from ui.components.assistant_action_result import assistant_action_result_card_html
from ui.copilot_request_policy import stock_workflow_request
from ui.views.copilot import (
    _apply_workflow_session_control,
    _assistant_action_confirm_label,
    _assistant_action_confirmation_target,
    _assistant_action_confirmation_target_matches,
    _assistant_action_execute_label,
    _first_confirmable_action_id,
    _latest_confirmable_assistant_action_turn,
    _workflow_session_control_options,
    copilot_answer_detail_html,
)


@pytest.mark.parametrize(
    "question,intent,symbol",
    [
        ("7203.TのAI調査を更新して", "research_update", "7203.T"),
        ("７２０３を詳しく確認したい", "cockpit_deep_dive", "7203.T"),
        ("7203.Tを詳しく調べて、確認レポートまで進めたい", "report_creation", "7203.T"),
        ("トヨタのAI調査を更新して", "research_update", "7203.T"),
        ("XYNO.TのAI調査を更新して", "research_update", None),
        ("7203.Tと6758.TのAI調査を更新して", "research_update", None),
        ("AI調査を更新して", "research_update", None),
    ],
)
def test_stock_request_resolves_a_single_local_symbol(question, intent, symbol):
    request = stock_workflow_request(question)
    assert request is not None
    assert (request.intent, request.symbol) == (intent, symbol)


@pytest.mark.parametrize(
    "question",
    [
        "7203.TのAI調査を更新してもいい？",
        "7203.TのAI調査を更新しないで",
        "7203.TのAI調査を更新する方法を教えて",
        "7203.TのAI調査を更新して、ニュースも更新して",
    ],
)
def test_stock_request_ignores_questions_negation_and_other_actions(question):
    assert stock_workflow_request(question) is None


def test_confirmation_html_explains_create_report_safety_boundary():
    action = get_assistant_action("create_decision_report")
    assert action is not None

    markup = assistant_action_confirmation_html(
        action=action,
        target_label="7203.T - Toyota",
        materials=("価格: あり", "AI予測: あり", "Research Evidence: あり"),
    )

    assert "実行前確認" in markup
    assert "7203.T - Toyota" in markup
    assert "最新情報の取得は行いません" in markup
    assert "スコア・予測・AI総合は変更しません" in markup
    assert "broker連携" in markup


def test_confirmation_html_warns_for_external_fetch_actions():
    action = get_assistant_action("update_research")
    assert action is not None

    markup = assistant_action_confirmation_html(
        action=action,
        target_label="7203.T",
        materials=("Research Evidence: なし",),
    )

    assert "最新のニュース・開示・IR候補を確認します" in markup
    assert "取得には少し時間がかかる場合" in markup
    assert "一部だけ取得できることもあります" in markup
    assert "この操作だけでは、スコアや予測値は変更されません" in markup


def test_refresh_news_confirmation_is_short_and_explicit():
    action = get_assistant_action("refresh_news")
    assert action is not None

    markup = assistant_action_confirmation_html(
        action=action,
        target_label="投資レーダー",
        materials=("価格: あり", "AI予測: あり"),
    )

    assert "投資レーダーのニュースを更新します" in markup
    assert "外部ニュースを取得し、重複を除いて投資レーダーへ保存します" in markup
    assert "更新には少し時間がかかる場合があります" in markup
    assert "ランキング・スコア・予測値は変更しません" in markup
    assert "使用する材料" not in markup
    assert "価格: あり" not in markup
    assert _assistant_action_confirm_label("refresh_news") == "ニュースを更新する前に確認"
    assert _assistant_action_execute_label("refresh_news") == "ニュースを更新"


def test_action_result_card_distinguishes_success_and_followups():
    result = AssistantActionResult(
        action_id="create_decision_report",
        status="success",
        title="確認レポートを作成しました",
        summary="7203.T の確認材料を整理しました。",
        user_message="確認用レポートを生成しました。",
        warnings=["売買推奨ではありません。"],
        completed_at=datetime(2026, 6, 19, 9, 0, tzinfo=UTC),
        followup_actions=["download_decision_report", "open_research_section"],
    )

    markup = assistant_action_result_card_html(result)

    assert "実行結果: 成功" in markup
    assert "確認レポートを作成しました" in markup
    assert "レポートを見る / 保存する" in markup
    assert "売買推奨ではありません" in markup
    assert "作成時刻: 2026-06-19 18:00 JST" in markup


def test_action_result_card_renders_update_research_partial_followups():
    result = AssistantActionResult(
        action_id="update_research",
        status="partial_success",
        title="AI調査を一部更新しました",
        summary="7203.T の根拠資料を2件反映しました。",
        user_message="取得できた材料をAI調査に反映しました。",
        details={
            "entry_count": 2,
            "source_counts": {"news": 1, "tdnet": 1},
            "warning_count": 2,
            "timeout_sources": ["company_ir"],
            "no_result_sources": ["edinet"],
        },
        warnings=["EDINETは該当情報なしでした。"],
        completed_at=datetime(2026, 6, 19, 9, 0, tzinfo=UTC),
        followup_actions=[
            "open_research_section",
            "create_decision_report",
            "retry_update_research",
        ],
    )

    markup = assistant_action_result_card_html(result)

    assert "実行結果: 一部成功" in markup
    assert "AI調査を一部更新しました" in markup
    assert "取得件数: 2件" in markup
    assert "資料別件数: news 1件 / tdnet 1件" in markup
    assert "注意点: 2件" in markup
    assert "時間切れ: company_ir" in markup
    assert "該当なし: edinet" in markup
    assert "確認レポートを作る" in markup
    assert "AI調査をもう一度更新する" in markup


def test_action_result_card_renders_refresh_news_summary_in_jst():
    result = AssistantActionResult(
        action_id="refresh_news",
        status="success",
        title="ニュースを更新しました",
        summary="投資レーダーへニュースを12件反映しました。",
        user_message="投資レーダーで確認できます。",
        details={
            "item_count": 12,
            "category_count": 4,
            "fetched_at": "2026-09-08T01:30:00+00:00",
        },
        completed_at=datetime(2026, 9, 8, 1, 31, tzinfo=UTC),
        followup_actions=["open_news_radar", "retry_refresh_news"],
    )

    markup = assistant_action_result_card_html(result)

    assert "ニュース: 12件" in markup
    assert "カテゴリ: 4件" in markup
    assert "更新時刻: 2026-09-08 10:30 JST" in markup
    assert "投資レーダーを開く" in markup
    assert "ニュースをもう一度更新する" in markup


def test_first_confirmable_action_prefers_update_research_when_planned_first():
    turn = {
        "assistant_tool_plan": json.dumps(
            {
                "steps": [
                    {"action_id": "update_research", "requires_confirmation": True},
                    {
                        "action_id": "create_decision_report",
                        "requires_confirmation": True,
                    },
                ]
            },
            ensure_ascii=False,
        )
    }

    assert _first_confirmable_action_id(turn) == "update_research"


def test_first_confirmable_action_accepts_refresh_news():
    turn = {
        "assistant_tool_plan": json.dumps(
            {
                "steps": [
                    {"action_id": "refresh_news", "requires_confirmation": True},
                ]
            },
            ensure_ascii=False,
        )
    }

    assert _first_confirmable_action_id(turn) == "refresh_news"


def test_first_confirmable_action_skips_already_recorded_action_result():
    result = AssistantActionResult(
        action_id="update_research",
        status="success",
        title="AI調査を更新しました",
        summary="7203.T の根拠資料を2件反映しました。",
        user_message="確認材料をAI調査に反映しました。",
    )
    turn = {
        "assistant_action_results": json.dumps(
            [result.model_dump(mode="json")], ensure_ascii=False
        ),
        "assistant_tool_plan": json.dumps(
            {
                "steps": [
                    {"action_id": "update_research", "requires_confirmation": True},
                    {
                        "action_id": "create_decision_report",
                        "requires_confirmation": True,
                    },
                ]
            },
            ensure_ascii=False,
        ),
    }

    assert _first_confirmable_action_id(turn) == "create_decision_report"


def test_old_confirmation_turn_is_not_offered_after_a_newer_turn():
    old_turn = {
        "turn_id": "old-turn",
        "status": "complete",
        "assistant_tool_plan": json.dumps(
            {"steps": [{"action_id": "update_research", "requires_confirmation": True}]},
            ensure_ascii=False,
        ),
    }
    newer_turn = {
        "turn_id": "new-turn",
        "status": "complete",
        "answer": "新しい相談への回答です。",
    }

    assert _latest_confirmable_assistant_action_turn([old_turn, newer_turn]) is None


def test_confirmation_target_binding_rejects_changed_symbol():
    turn = {
        "turn_id": "turn-1",
        "context_id": "copilot_cockpit_overview",
        "decision_report_symbol": "7203.T",
    }
    binding = _assistant_action_confirmation_target(
        turn,
        action_id="update_research",
    )

    assert _assistant_action_confirmation_target_matches(binding, binding)
    assert not _assistant_action_confirmation_target_matches(
        {**binding, "symbol": "AAPL"},
        binding,
    )


def test_first_confirmable_action_reads_guided_workflow_before_tool_plan():
    context = build_assistant_context(
        current_page="cockpit",
        user_question="この銘柄を詳しく確認したい",
        page_state={"selected_symbol": "7203.T"},
        material_state={
            "price_data_status": "available",
            "forecast_status": "available",
            "research_status": "missing",
        },
    )
    workflow = build_deterministic_guided_workflow(context)
    assert workflow is not None
    turn = {
        "assistant_guided_workflow": workflow.model_dump_json(),
        "assistant_tool_plan": json.dumps(
            {
                "steps": [
                    {
                        "action_id": "create_decision_report",
                        "requires_confirmation": True,
                    }
                ]
            },
            ensure_ascii=False,
        ),
    }

    assert _first_confirmable_action_id(turn) == "update_research"


def test_first_confirmable_action_uses_workflow_session_progression():
    context = build_assistant_context(
        current_page="cockpit",
        user_question="この銘柄を詳しく確認したい",
        page_state={"selected_symbol": "7203.T"},
        material_state={
            "price_data_status": "available",
            "forecast_status": "available",
            "research_status": "missing",
        },
    )
    workflow = build_deterministic_guided_workflow(context)
    assert workflow is not None
    session = start_session(workflow)
    assert session is not None
    result = AssistantActionResult(
        action_id="update_research",
        status="success",
        title="AI調査を更新しました",
        summary="7203.T の根拠資料を2件反映しました。",
        user_message="取得結果を確認しました。",
        followup_actions=["create_decision_report"],
    )
    updated_session = apply_action_result(session, "workflow_update_research", result)
    turn = {
        "assistant_workflow_session": updated_session.model_dump_json(),
        "assistant_action_results": json.dumps(
            [result.model_dump(mode="json")], ensure_ascii=False
        ),
        "assistant_tool_plan": json.dumps(
            {
                "steps": [
                    {"action_id": "update_research", "requires_confirmation": True},
                    {
                        "action_id": "create_decision_report",
                        "requires_confirmation": True,
                    },
                ]
            },
            ensure_ascii=False,
        ),
    }

    assert _first_confirmable_action_id(turn) == "create_decision_report"


def test_first_confirmable_action_does_not_fallback_when_session_failed():
    context = build_assistant_context(
        current_page="cockpit",
        user_question="この銘柄を詳しく確認したい",
        page_state={"selected_symbol": "7203.T"},
        material_state={
            "price_data_status": "available",
            "forecast_status": "available",
            "research_status": "missing",
        },
    )
    workflow = build_deterministic_guided_workflow(context)
    assert workflow is not None
    session = start_session(workflow)
    assert session is not None
    result = AssistantActionResult(
        action_id="update_research",
        status="failed",
        title="AI調査を更新できませんでした",
        summary="外部情報を確認できませんでした。",
        user_message="取得済み材料で確認してください。",
        followup_actions=["answer_with_existing_materials", "retry_update_research"],
    )
    failed_session = apply_action_result(session, "workflow_update_research", result)
    turn = {
        "assistant_workflow_session": failed_session.model_dump_json(),
        "assistant_action_results": json.dumps(
            [result.model_dump(mode="json")], ensure_ascii=False
        ),
        "assistant_tool_plan": json.dumps(
            {
                "steps": [
                    {
                        "action_id": "create_decision_report",
                        "requires_confirmation": True,
                    }
                ]
            },
            ensure_ascii=False,
        ),
    }

    assert _first_confirmable_action_id(turn) == ""


def test_workflow_session_retry_control_allows_failed_research_confirmation_again():
    context = build_assistant_context(
        current_page="cockpit",
        user_question="この銘柄を詳しく確認したい",
        page_state={"selected_symbol": "7203.T"},
        material_state={
            "price_data_status": "available",
            "forecast_status": "available",
            "research_status": "missing",
        },
    )
    workflow = build_deterministic_guided_workflow(context)
    assert workflow is not None
    session = start_session(workflow)
    assert session is not None
    failed = apply_action_result(
        session,
        "workflow_update_research",
        AssistantActionResult(
            action_id="update_research",
            status="failed",
            title="AI調査を更新できませんでした",
            summary="外部情報を確認できませんでした。",
            user_message="取得済み材料で確認してください。",
            followup_actions=["answer_with_existing_materials", "retry_update_research"],
        ),
    )

    options = _workflow_session_control_options(failed)
    retried = _apply_workflow_session_control(
        failed,
        "retry_step",
        "workflow_update_research",
    )
    turn = {
        "status": "complete",
        "assistant_workflow_session": retried.model_dump_json(),
        "assistant_action_results": json.dumps(
            [
                {
                    "action_id": "update_research",
                    "status": "failed",
                    "title": "AI調査を更新できませんでした",
                    "summary": "外部情報を確認できませんでした。",
                    "user_message": "取得済み材料で確認してください。",
                }
            ],
            ensure_ascii=False,
        ),
    }

    assert [option["label"] for option in options] == [
        "AI調査をもう一度更新",
        "今ある材料で確認",
        "フローを中止",
    ]
    assert _first_confirmable_action_id(turn) == "update_research"
    assert _latest_confirmable_assistant_action_turn([turn]) == (turn, "update_research")
    assert (
        _latest_confirmable_assistant_action_turn(
            [{**turn, "assistant_workflow_session": failed.model_dump_json()}]
        )
        is None
    )


def test_workflow_session_continue_existing_materials_moves_to_report_confirmation():
    context = build_assistant_context(
        current_page="cockpit",
        user_question="この銘柄を詳しく確認したい",
        page_state={"selected_symbol": "7203.T"},
        material_state={
            "price_data_status": "available",
            "forecast_status": "available",
            "research_status": "missing",
        },
    )
    workflow = build_deterministic_guided_workflow(context)
    assert workflow is not None
    session = start_session(workflow)
    assert session is not None
    failed = apply_action_result(
        session,
        "workflow_update_research",
        AssistantActionResult(
            action_id="update_research",
            status="failed",
            title="AI調査を更新できませんでした",
            summary="外部情報を確認できませんでした。",
            user_message="取得済み材料で確認してください。",
            followup_actions=["answer_with_existing_materials", "retry_update_research"],
        ),
    )

    recovered = _apply_workflow_session_control(
        failed,
        "continue_with_existing_materials",
        "workflow_update_research",
    )
    turn = {
        "assistant_workflow_session": recovered.model_dump_json(),
        "assistant_action_results": json.dumps(
            [
                {
                    "action_id": "update_research",
                    "status": "failed",
                    "title": "AI調査を更新できませんでした",
                    "summary": "外部情報を確認できませんでした。",
                    "user_message": "取得済み材料で確認してください。",
                }
            ],
            ensure_ascii=False,
        ),
    }

    assert recovered.active_step_id == "workflow_create_report"
    assert _first_confirmable_action_id(turn) == "create_decision_report"


def test_first_confirmable_action_does_not_fallback_when_session_gate_blocked():
    turn = {
        "assistant_workflow_session_gate": "blocked",
        "assistant_tool_plan": json.dumps(
            {
                "steps": [
                    {"action_id": "update_research", "requires_confirmation": True},
                    {
                        "action_id": "create_decision_report",
                        "requires_confirmation": True,
                    },
                ]
            },
            ensure_ascii=False,
        ),
    }

    assert _first_confirmable_action_id(turn) == ""


def test_copilot_answer_detail_html_renders_workflow_session_status_card():
    context = build_assistant_context(
        current_page="cockpit",
        user_question="この銘柄を詳しく確認したい",
        page_state={"selected_symbol": "7203.T"},
        material_state={
            "price_data_status": "available",
            "forecast_status": "available",
            "research_status": "missing",
        },
    )
    workflow = build_deterministic_guided_workflow(context)
    assert workflow is not None
    session = start_session(workflow)
    assert session is not None
    turn = {
        "intent": "stock_summary",
        "answer": "確認順を整理します。",
        "reasons": "価格チャート",
        "cautions": "売買推奨ではありません。",
        "next_checkpoints": "根拠資料を確認します。",
        "memo_points": "",
        "assistant_workflow_session": session.model_dump_json(),
        "assistant_guided_workflow": workflow.model_dump_json(),
        "assistant_tool_plan": "",
    }

    markup = copilot_answer_detail_html(turn)

    assert "確認フロー" in markup
    assert "進行状態: 進行中" in markup
    assert "現在: AI調査を更新" in markup
    assert "確認待ち" in markup
    assert "実行できません" not in markup


def test_copilot_answer_detail_html_renders_guided_workflow_card():
    context = build_assistant_context(
        current_page="cockpit",
        user_question="この銘柄を詳しく確認したい",
        page_state={"selected_symbol": "7203.T"},
        material_state={
            "price_data_status": "available",
            "forecast_status": "available",
            "research_status": "missing",
        },
    )
    workflow = build_deterministic_guided_workflow(context)
    assert workflow is not None
    turn = {
        "intent": "stock_summary",
        "answer": "確認順を整理します。",
        "reasons": "価格チャート",
        "cautions": "売買推奨ではありません。",
        "next_checkpoints": "根拠資料を確認します。",
        "memo_points": "",
        "assistant_guided_workflow": workflow.model_dump_json(),
        "assistant_tool_plan": "",
    }

    markup = copilot_answer_detail_html(turn)

    assert "確認フロー" in markup
    assert "価格・予測を確認" in markup
    assert "AI調査を更新" in markup
    assert "実行前確認" in markup
    assert "確認レポートを作る" in markup
    assert "?smai_page=cockpit" in markup
    assert "このフローは確認手順の案内です" in markup


def test_copilot_answer_detail_html_renders_action_result_cards():
    result = AssistantActionResult(
        action_id="create_decision_report",
        status="cancelled",
        title="確認レポートをキャンセルしました",
        summary="実行前にキャンセルしました。",
        user_message="データ取得やスコア変更は行っていません。",
        completed_at=datetime(2026, 6, 19, 9, 0, tzinfo=UTC),
    )
    turn = {
        "intent": "stock_summary",
        "answer": "確認順を整理します。",
        "reasons": "価格チャート",
        "cautions": "売買推奨ではありません。",
        "next_checkpoints": "根拠資料を確認します。",
        "memo_points": "",
        "assistant_action_results": json.dumps(
            [result.model_dump(mode="json")], ensure_ascii=False
        ),
        "assistant_tool_plan": "",
    }

    markup = copilot_answer_detail_html(turn)

    assert "実行結果: キャンセル" in markup
    assert "データ取得やスコア変更は行っていません" in markup
