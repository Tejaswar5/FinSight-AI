# Development Roadmap

1. Replace single active CSV with SQLAlchemy repositories and organization-scoped transactions.
2. Add JWT access/refresh authentication, password hashing, RBAC and tenant isolation.
3. Persist uploaded documents, chunks, scenarios, conversations, agent events and report metadata.
4. Move ingestion to Celery; add task status/progress and retries; use Redis caching with explicit invalidation.
5. Add hybrid BM25 + vector retrieval, cross-encoder reranking, source-grounded refusal tests and retrieval evaluation.
6. Add dedicated forecasting/revenue models, backtesting, confidence intervals and model monitoring.
7. Expand LangGraph with validation and report specialists, typed shared state and durable traces.
8. Add Playwright end-to-end tests, frontend unit tests, coverage thresholds and dependency/security scans.
9. Deploy with S3, ECS/EC2, RDS, ElastiCache, Secrets Manager, CloudWatch and TLS; configure backups and recovery.
