from __future__ import annotations

import json
from collections.abc import Callable, Mapping, Sequence
from uuid import uuid4

from backend.assistant import (
    AssistantActionResult,
    build_assistant_context,
    build_deterministic_guided_workflow,
    start_session,
)
from backend.reporting import (
    DecisionReportContext,
    DecisionReportSection,
    build_decision_report_context,
    build_report_section,
)
from ui.components.assistant import SmaiAssistantContext, assistant_context_to_report_context
from ui.copilot_request_policy import StockWorkflowRequest
from ui.rebalance_app import MarketDataPreview

COPILOT_STOCK_CONTEXT_ID = "copilot_stock_workflow"


def _stock_workflow_context(
    turn: Mapping[str, str], report_context: DecisionReportContext | None
) -> SmaiAssistantContext:
    return SmaiAssistantContext(
        context_id=COPILOT_STOCK_CONTEXT_ID,
        page_key="cockpit",
        page_label="銘柄コックピット",
        section_key="stock_workflow",
        section_label="銘柄の確認",
        lead="選択した銘柄の確認手順です。",
        summary={"銘柄": turn.get("symbol", ""), "会社名": turn.get("company_name", "")},
        report_context=report_context,
    )


def build_stock_workflow_turn(
    *, question: str, request: StockWorkflowRequest, user_id: str, fallback: SmaiAssistantContext
) -> dict[str, str]:
    turn = {
        "turn_id": uuid4().hex,
        "status": "complete",
        "context_id": fallback.context_id,
        "context_label": fallback.page_label,
        "question": question,
        "answer": "銘柄を1つ指定してください。例：7203.T（トヨタ自動車）",
        "stock_workflow_user_id": user_id,
    }
    if not request.symbol:
        return turn

    company = request.company or ""
    context = build_assistant_context(
        current_page="cockpit",
        user_question=question,
        page_state={"active_symbol": request.symbol},
    )
    workflow = build_deterministic_guided_workflow(context, stock_intent=request.intent)
    session = start_session(workflow) if workflow is not None else None
    if workflow is None or session is None:
        turn["answer"] = "確認手順を作成できませんでした。銘柄コックピットでご確認ください。"
        return turn
    turn.update(
        symbol=request.symbol,
        company_name=company,
        context_id=COPILOT_STOCK_CONTEXT_ID,
        context_label=f"{request.symbol} - {company}" if company else request.symbol,
        answer=f"{request.symbol} の確認手順を用意しました。",
        assistant_workflow_session=session.model_dump_json(),
        assistant_workflow_session_gate="passed",
    )
    return turn


def active_stock_workflow_context(
    history: Sequence[Mapping[str, str]],
    load_report: Callable[[str], DecisionReportContext | None] | None,
) -> SmaiAssistantContext | None:
    if not history or history[-1].get("context_id") != COPILOT_STOCK_CONTEXT_ID:
        return None
    turn = history[-1]
    symbol = turn.get("symbol", "")
    if not symbol:
        return None
    report = load_report(symbol) if load_report is not None else None
    research_summary = _research_summary_for_turn(turn, symbol)
    if research_summary is not None:
        sections = [*report.sections, research_summary] if report else [research_summary]
        report = build_decision_report_context(title=f"{symbol} の確認材料", sections=sections)
    return _stock_workflow_context(turn, report)


def _research_summary_for_turn(
    turn: Mapping[str, str], symbol: str
) -> DecisionReportSection | None:
    try:
        results = json.loads(turn.get("assistant_action_results") or "[]")
    except json.JSONDecodeError:
        return None
    if not isinstance(results, list):
        return None
    for item in reversed(results):
        if not isinstance(item, dict) or item.get("action_id") != "update_research":
            continue
        try:
            result = AssistantActionResult.model_validate(item)
        except ValueError:
            return None
        if (
            result.status not in {"success", "partial_success"}
            or result.details.get("symbol") != symbol
        ):
            return None
        return build_report_section(
            title="根拠資料",
            source_kind="research",
            symbol=symbol,
            summary={"取得結果": result.summary, "資料数": result.details.get("entry_count")},
            warnings=result.warnings,
        )
    return None


def assistant_action_report_context(context: SmaiAssistantContext) -> DecisionReportContext | None:
    if context.context_id == COPILOT_STOCK_CONTEXT_ID:
        return context.report_context
    return assistant_context_to_report_context(context)


def stock_report_from_preview(symbol: str, preview: MarketDataPreview) -> DecisionReportContext:
    last_bar = preview.bars[-1]
    sections = [
        build_report_section(
            title="価格",
            source_kind="cockpit",
            provider=last_bar.provider,
            symbol=symbol,
            as_of=last_bar.ts.date(),
            summary={"終値": last_bar.close, "取得日": last_bar.ts.date().isoformat()},
        )
    ]
    forecast_rows = preview.advanced_forecast_consensus_rows or preview.forecast_metric_rows
    if forecast_rows:
        sections.append(
            build_report_section(
                title="AI予測",
                source_kind="cockpit",
                symbol=symbol,
                as_of=last_bar.ts.date(),
                summary=forecast_rows[0],
            )
        )
    return build_decision_report_context(title=f"銘柄コックピット - {symbol}", sections=sections)
