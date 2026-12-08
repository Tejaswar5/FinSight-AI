# Multi-Agent Architecture

Current LangGraph workflow is intentionally bounded and compact:

```mermaid
flowchart TD
  Start([Question]) --> Supervisor[Intent classifier / supervisor]
  Supervisor --> Retrieve[Document retrieval node]
  Retrieve --> Analyst[Deterministic financial analyst]
  Analyst --> Answer[Answer synthesis node]
  Answer --> End([Response])
```

`app/agent.py` currently contains the supervisor/classifier, retrieval, deterministic analyst and synthesis nodes. Groq/OpenAI is optional. Financial arithmetic is calculated by `app/finance.py`; the model is instructed not to invent values. `recursion_limit=8` bounds graph execution. Separate forecasting, validation and report-generation specialist graph nodes with durable execution records remain future work.
