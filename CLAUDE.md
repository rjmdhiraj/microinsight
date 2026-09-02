# MicroInsight

Before starting any task, read `docs/BRIEF.md`, `docs/DESIGN.md` and `PROJECT_STATUS.md`.
If `docs/ARCHITECTURE.md` exists, read it too.

## Working rules
- Do ONE task at a time. When done, stop, summarize, and wait for my review.
- Before writing code for a non-trivial task, state your plan and assumptions in a few lines.
- Write tests for anything touching auth, tenancy, ingestion, anomaly detection or RCA. Run them. Never claim tests pass without running them and showing the output.
- Never hardcode secrets. Use `.env` (gitignored) and keep `.env.example` current.
- Never fabricate metrics, logs, traces or RCA output. Any demo data must be labeled "Sample data" in the UI and code.
- If a credential or external service is missing, build behind an interface, mock it, and tell me exactly what is needed. Do not pretend it works.
- The backend enforces authentication, authorization and tenant isolation. Never rely on frontend checks.
- Do not add dependencies without a reason. Verify versions are current and compatible, then pin them.
- Do not rewrite working code without a stated reason.
- Commit after each working task with a clear message.
- Update `PROJECT_STATUS.md` at the end of every task. Mark a feature done only if it is implemented AND tested.

## Stack
Next.js (App Router) + TypeScript + Tailwind + shadcn/ui + TanStack Query + Recharts + Framer Motion
FastAPI + Pydantic + SQLAlchemy + Alembic | PostgreSQL | Redis | OpenTelemetry Collector | Docker Compose
Python ai-engine (pandas, numpy, scikit-learn)

## Repo layout
frontend/  backend/  ai-engine/  infra/  docs/  tests/

## Commands
`make up` start everything | `make test` run all tests | `make down` stop
(Create these in the scaffold task if they do not exist yet.)
