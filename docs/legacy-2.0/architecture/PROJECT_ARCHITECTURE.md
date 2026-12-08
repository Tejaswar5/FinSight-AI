# Project Architecture

```mermaid
flowchart LR
  Browser[React + Vite] -->|REST| API[FastAPI]
  API --> Finance[Pandas financial services]
  API --> Forecast[Forecast and scenario services]
  API --> Graph[LangGraph workflow]
  Graph --> RAG[Retriever]
  RAG --> Chroma[(ChromaDB)]
  RAG --> Embed[Sentence Transformers]
  Graph --> LLM[Optional Groq / OpenAI]
  API --> Files[Local upload and report storage]
  Compose[Docker Compose] -. optional services .-> PG[(PostgreSQL)]
  Compose -. optional services .-> Redis[(Redis)]
```

The browser never performs authoritative financial arithmetic. FastAPI validates requests and delegates to focused modules. Financial calculations are deterministic; LLM synthesis can explain results but must not replace them. The current active dataset is one local CSV, so this is a single-workspace development deployment.

## Request lifecycle
1. Browser uploads file or requests an analysis.
2. API validates type, size and required columns.
3. Financial data is normalized and written to the configured active CSV.
4. Financial endpoints calculate summaries, variances, anomalies, forecasts or scenarios in Python.
5. Document files are extracted, chunked, embedded and stored in Chroma.
6. Chat requests run through a bounded LangGraph workflow and return source labels where retrieval succeeds.
