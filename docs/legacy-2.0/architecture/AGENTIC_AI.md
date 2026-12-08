# FinSight Agentic AI workflow

FinSight uses LangGraph to coordinate a stateful financial-analysis workflow:

1. **Supervisor / intent classification** labels a request as financial analysis, document-assisted finance, or a general financial question.
2. **RAG retrieval** searches the ChromaDB knowledge base with hybrid vector + BM25 retrieval and returns source metadata.
3. **Deterministic analysis** computes a baseline answer from the active financial dataset so the LLM is not the source of truth for numeric totals.
4. **LLM agent** uses the configured Groq or OpenAI chat model. When credentials are configured, LangChain tool calling is enabled.
5. **Tool execution** is managed by LangGraph's ToolNode. The model can call `financial_summary_tool`, `department_variance_tool`, and `anomaly_detection_tool`; tool results return to the agent for another reasoning step.
6. **Final response** combines model synthesis, deterministic analysis, and retrieved source labels. Without an API key, the application falls back to deterministic analytics and retrieved document excerpts.

## Configure

Set `LLM_PROVIDER=groq` or `LLM_PROVIDER=openai` and provide the corresponding API key in the project-root `.env`. Never commit real API keys. Install backend requirements before running the API.

## Boundaries

The agent is an analytical assistant, not an autonomous financial adviser or transaction executor. It does not move money, submit payments, or change financial records. Tool results are computed from the currently active local financial dataset. RAG answers depend on the quality and text extractability of uploaded documents.
