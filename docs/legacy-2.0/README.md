# Historical FinSight 2.0 reference archive

These documents and source snippets are retained from the uploaded `FinSight-AI-Recovered-For-Review.zip` for traceability. They describe the older 2.0 prototype and are **not** the active 3.0 implementation. In particular, the archived RAG/agent snippets rely on optional LangChain/Chroma/embedding packages and use a global-file data access pattern; they are not imported by the current application.

The active implementation is in `backend/app/`: a lightweight database-scoped agent workflow, lexical document retrieval, SQLAlchemy persistence, and a NumPy/Pandas ML pipeline. The old Celery worker files are archived only; the active deployment intentionally does not require Redis or Celery.
