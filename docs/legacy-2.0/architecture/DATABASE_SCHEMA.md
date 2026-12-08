# Database Schema

`database/migrations/001_initial_schema.sql` defines organizations, users, departments, financial_records, budgets, actual_expenses, forecasts, financial_scenarios, uploaded_documents, document_chunks, ai_conversations, agent_executions and generated_reports. Foreign keys cascade from organization ownership; financial amounts use NUMERIC(18,2); role and non-negative budget constraints are included; common organization/period lookups are indexed.

The migration is a baseline design artifact and is not automatically applied by the current API. Compose provides a local PostgreSQL 16 service. Apply with `psql` only after setting a secure password and reviewing the schema for your deployment.
