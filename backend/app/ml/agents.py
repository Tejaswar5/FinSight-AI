from __future__ import annotations

from typing import Any, TypedDict

from sqlalchemy.orm import Session

from ..ai import synthesize_answer
from ..finance import deterministic_answer
from .hybrid_rag import hybrid_search_documents

_DOCUMENT_TERMS = {"policy", "document", "according", "guideline", "approval", "contract", "uploaded", "report", "receipt", "compliance", "travel"}
_FINANCE_TERMS = {"budget", "spend", "expense", "variance", "forecast", "anomaly", "department", "financial", "revenue", "cost", "actual", "margin"}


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


class AgentState(TypedDict, total=False):
    question: str
    organization_id: int
    financial_frame: Any
    db: Session
    intent: str
    evidence: list[dict]
    retrieval_backend: str
    deterministic_answer: str
    analysis: dict
    answer: str
    mode: str
    trace: list[dict]


def _build_graph():
    from langgraph.graph import END, START, StateGraph

    graph = StateGraph(AgentState)

    def intent_agent(state: AgentState) -> dict:
        result = classify_intent(state["question"])
        return {"intent": result, "trace": [{"agent": "intent_agent", "status": "complete", "result": result}]}

    def research_agent(state: AgentState) -> dict:
        evidence, backend = hybrid_search_documents(state["db"], state["organization_id"], state["question"], limit=5)
        return {"evidence": evidence, "retrieval_backend": backend, "trace": state.get("trace", []) + [{"agent": "research_agent", "status": "complete", "documents_found": len(evidence), "backend": backend}]}

    def finance_agent(state: AgentState) -> dict:
        answer, analysis = deterministic_answer(state["question"], state["financial_frame"])
        return {"deterministic_answer": answer, "analysis": analysis, "trace": state.get("trace", []) + [{"agent": "finance_agent", "status": "complete", "numeric_source_of_truth": True}]}

    def response_agent(state: AgentState) -> dict:
        answer = state.get("deterministic_answer", "")
        evidence = state.get("evidence", [])
        if evidence:
            answer += "\n\nRelevant workspace documents:\n" + "\n".join(
                f"[{item['source']}, chunk {item['chunk'] + 1}] {item['content'][:260]}" for item in evidence[:3]
            )
        synthesized, mode = synthesize_answer(state["question"], state.get("analysis", {}), evidence)
        if synthesized:
            answer = synthesized
        return {"answer": answer, "mode": mode, "trace": state.get("trace", []) + [{"agent": "response_agent", "status": "complete", "mode": mode}]}

    graph.add_node("intent_agent", intent_agent)
    graph.add_node("research_agent", research_agent)
    graph.add_node("finance_agent", finance_agent)
    graph.add_node("response_agent", response_agent)
    graph.add_edge(START, "intent_agent")
    graph.add_edge("intent_agent", "research_agent")
    graph.add_edge("research_agent", "finance_agent")
    graph.add_edge("finance_agent", "response_agent")
    graph.add_edge("response_agent", END)
    return graph.compile()


def run_multi_agent_workflow(db: Session, organization_id: int, question: str, financial_frame) -> dict:
    state: AgentState = {
        "db": db, "organization_id": organization_id,
        "question": question, "financial_frame": financial_frame,
    }
    try:
        from langgraph.graph import StateGraph  # noqa: F401
        result = _build_graph().invoke(state)
        orchestrator = "langgraph"
    except Exception:
        # A deterministic four-agent pipeline keeps chat operational when optional
        # orchestration dependencies are absent or a graph cannot be initialized.
        intent = classify_intent(question)
        evidence, backend = hybrid_search_documents(db, organization_id, question, limit=5)
        answer, analysis = deterministic_answer(question, financial_frame)
        deterministic = answer
        if evidence:
            answer += "\n\nRelevant workspace documents:\n" + "\n".join(
                f"[{item['source']}, chunk {item['chunk'] + 1}] {item['content'][:260]}" for item in evidence[:3]
            )
        synthesized, mode = synthesize_answer(question, analysis, evidence)
        if synthesized:
            answer = synthesized
        result = {
            "intent": intent, "evidence": evidence, "retrieval_backend": backend,
            "deterministic_answer": deterministic, "analysis": analysis,
            "answer": answer, "mode": mode,
            "trace": [
                {"agent": "intent_agent", "status": "complete", "result": intent},
                {"agent": "research_agent", "status": "complete", "documents_found": len(evidence), "backend": backend},
                {"agent": "finance_agent", "status": "complete", "numeric_source_of_truth": True},
                {"agent": "response_agent", "status": "complete", "mode": mode},
            ],
        }
        orchestrator = "deterministic-graph-fallback"
    evidence = result.get("evidence", [])
    return {
        "answer": result.get("answer", ""), "intent": result.get("intent", "general_financial_question"),
        "sources": sorted({item["source"] for item in evidence}),
        "analysis": result.get("analysis", {}), "mode": result.get("mode", "deterministic"),
        "retrieval_backend": result.get("retrieval_backend", "lexical-only"),
        "orchestrator": orchestrator, "agents": result.get("trace", []),
        "workflow": [
            {"stage": {
                "intent_agent": "intent_classification",
                "research_agent": "workspace_retrieval",
                "finance_agent": "deterministic_financial_analysis",
                "response_agent": "answer_synthesis",
            }.get(item.get("agent"), item.get("agent", "agent")),
             "status": item.get("status", "complete"),
             **{k: v for k, v in item.items() if k not in {"agent", "status"}}}
            for item in result.get("trace", [])
        ],
        "deterministic_answer": result.get("deterministic_answer", ""),
    }
