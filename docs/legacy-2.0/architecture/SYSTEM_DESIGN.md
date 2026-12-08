# System Design

## Components
- React/Vite dashboard: presentation, charts, file selection and REST calls.
- FastAPI: API boundary, validation, file-size/type checks and response serialization.
- Finance services: Pandas aggregation and deterministic formulas.
- Forecast service: ordinary least-squares trend over ordered period totals; negative projections floored at zero.
- Scenario service: percentage-based expense and revenue adjustment.
- RAG: PDF/TXT/Markdown extraction, recursive chunking, MiniLM embeddings and Chroma similarity search.
- LangGraph: classify → retrieve → analyze → answer, with recursion limit configured at invocation.

## Boundaries and limitations
PostgreSQL and Redis run in Compose and a relational baseline schema is supplied, but API repositories do not yet persist runtime records to them. The active financial dataset is file-based. Authentication, authorization and production rate limiting are not implemented. See DEVELOPMENT_ROADMAP.md.
