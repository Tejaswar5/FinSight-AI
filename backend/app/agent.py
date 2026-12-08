"""Bounded FP&A assistant workflow with deterministic tools and grounded retrieval.

This deliberately avoids an autonomous tool-execution framework. The workflow has
explicit, testable stages; financial calculations remain local and authoritative.
"""
from __future__ import annotations

from sqlalchemy.orm import Session

from .ai import synthesize_answer
from .documents import search_documents
from .finance import deterministic_answer

_DOCUMENT_TERMS = {
    "policy", "document", "according", "guideline", "approval", "contract",
    "uploaded", "report", "receipt", "compliance", "travel",
}
_FINANCE_TERMS = {
    "budget", "spend", "expense", "variance", "forecast", "anomaly",
    "department", "financial", "revenue", "cost", "actual", "margin",
}


def classify_intent(question: str) -> str:
    tokens = set(question.lower().split())
    has_document = any(term in tokens for term in _DOCUMENT_TERMS)
    has_finance = any(term in tokens for term in _FINANCE_TERMS)
    if has_document and has_finance:
        return "financial_analysis_and_document_research"
    if has_document:
        return "document_research"
    if has_finance:
        return "financial_analysis"
    return "general_financial_question"


def run_financial_agent(db: Session, organization_id: int, question: str, financial_frame) -> dict:
    """Execute the specialized LangGraph workflow or its deterministic fallback."""
    from .ml.agents import run_multi_agent_workflow
    return run_multi_agent_workflow(db, organization_id, question, financial_frame)
