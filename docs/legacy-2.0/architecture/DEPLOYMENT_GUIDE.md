# Deployment Guide

## Local
Use the PowerShell instructions in the root README. Local API: port 8000; Vite: 5173.

## Docker
Copy `.env.example` to `.env`, then run `docker compose up --build`. Frontend is on port 3000; API on 8000; PostgreSQL on 5432; Redis on 6379. Compose services are development defaults, not hardened production settings.

## AWS-ready target (not deployed by this repository)
- React static assets: S3 + CloudFront.
- FastAPI and Celery workers: ECS Fargate or EC2.
- Relational data: RDS PostgreSQL.
- Cache/broker: ElastiCache Redis.
- Original documents/reports: S3 with encryption and lifecycle policies.
- Secrets: AWS Secrets Manager + task roles.
- Logs/metrics/alarms: CloudWatch.
- Networking: private subnets for app/data, ALB with TLS, security groups, backups and disaster-recovery plan.

The AWS target is an architecture recommendation only; no AWS resources are provisioned by the ZIP.
