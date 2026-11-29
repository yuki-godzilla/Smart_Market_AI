"""Validate claims and references before accepting an Assistant Gateway reply."""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Sequence
from decimal import Decimal
from typing import Literal

from backend.assistant.gateway_contracts import (
    AssistantGatewayRequest,
    AssistantGatewayResponse,
)
from backend.assistant.response_sanitizer import contains_investment_advice

_DATA_TASKS = {
    "stock_summary",
    "forecast_risk_compare",
    "news_materials",
    "rag_summary",
    "decision_report_draft",
    "report_export_summary",
}
_DATA_INTENTS = {"score", "forecast", "direction", "ranking", "risk", "research"}
_NUMBER = re.compile(
    r"(?<![A-Za-z0-9.])([+-]?(?:[0-9]{1,3}(?:,[0-9]{3})+|[0-9]+)(?:\.[0-9]+)?)"
    r"(?:[ \t]*(%|兆円|億円|万円|円|ドル|倍|点|件|銘柄|日|週|年|か月|位|株))?"
)
_DATE = re.compile(r"(?<!\d)(\d{4})(?:[-/](\d{1,2})[-/](\d{1,2})(?!\d)|年(\d{1,2})月(\d{1,2})日)")
_LIST_MARKER = re.compile(r"^[ \t]*\d{1,2}[.)][ \t]+", re.MULTILINE)


def assistant_answer_rejection(
    request: AssistantGatewayRequest,
    response: AssistantGatewayResponse,
    *,
    intent: str,
) -> (
    Literal["empty_llm_answer", "unsafe_llm_presentation", "unknown_evidence", "unsupported_number"]
    | None
):
    if not response.answer.strip():
        return "empty_llm_answer"
    texts = (
        response.answer,
        *response.materials,
        *response.cautions,
        *response.next_checkpoints,
    )
    if any(contains_investment_advice(text) for text in texts):
        return "unsafe_llm_presentation"

    sections = {section.section_id: section for section in request.context.sections}
    for reference in response.referenced_sections:
        section = sections.get(reference.section_id)
        if (
            section is None
            or reference.title != section.title
            or reference.source_kind != section.source_kind
        ):
            return "unknown_evidence"

    if request.task_type not in _DATA_TASKS and intent not in _DATA_INTENTS:
        return None
    symbols = {
        section.symbol
        for section in sections.values()
        if section.symbol and any(char.isalpha() for char in section.symbol)
    }
    cited_values: list[str] = []
    for section_id in {reference.section_id for reference in response.referenced_sections}:
        section = sections[section_id]
        cited_values.extend(section.summary.values())
        cited_values.extend(section.notes)
        cited_values.extend(value for row in section.rows for value in row.values())
    if _claims(texts, symbols) - _claims(cited_values, symbols):
        return "unsupported_number"
    return None


def _claims(texts: Sequence[str], symbols: set[str]) -> set[str]:
    claims: set[str] = set()
    for text in texts:
        normalized = unicodedata.normalize("NFKC", text).replace("−", "-")
        for symbol in symbols:
            normalized = re.sub(
                rf"(?<![A-Za-z0-9.]){re.escape(symbol)}(?![A-Za-z0-9.])",
                " ",
                normalized,
                flags=re.IGNORECASE,
            )
        normalized = _LIST_MARKER.sub("", normalized)
        for match in _DATE.finditer(normalized):
            year, month, day, jp_month, jp_day = match.groups()
            claims.add(f"{year}-{int(month or jp_month):02d}-{int(day or jp_day):02d}")
        normalized = _DATE.sub(" ", normalized)
        for number, unit in _NUMBER.findall(normalized):
            value = Decimal(number.replace(",", ""))
            claims.add(f"{value.normalize():f}{unit}")
    return claims
