# Resume project description

**FinSight AI Enterprise 2.0 | Agentic Financial Planning & Intelligence Platform**

**Technologies:** Python, FastAPI, LangChain, LangGraph, Groq/OpenAI APIs, RAG, ChromaDB, Sentence Transformers, BM25, React, PostgreSQL, Docker

- Built a financial intelligence platform with FastAPI analytics APIs for budget variance, forecasting, scenario analysis and anomaly detection.
- Implemented a LangGraph workflow with intent classification, deterministic financial analysis, LLM tool calling and iterative tool execution through LangChain.
- Developed a document RAG pipeline using PDF/TXT/Markdown extraction, overlapping text chunking, Sentence Transformer embeddings and persistent ChromaDB storage.
- Improved retrieval with hybrid semantic-vector and BM25 keyword search, Reciprocal Rank Fusion and optional cross-encoder reranking.
- Integrated configurable Groq/OpenAI model providers and grounded responses with retrieved document source references; retained deterministic fallback when LLM credentials are unavailable.

**Interview evidence to prepare:** demonstrate uploading a PDF policy, searching for a clause, asking the agent for a budget variance, and showing which LangGraph tool was called and which source chunk supported the answer. Do not claim AWS deployment, production RBAC, or production PostgreSQL persistence unless those components are implemented and verified in your running environment.
