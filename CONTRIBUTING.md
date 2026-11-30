# Contributing to MicroInsight

Thank you for your interest in contributing to MicroInsight! This document outlines our development workflows, coding standards, and pull request process.

---

## 1. Development Prerequisites

To set up a local development environment, ensure you have:
- **Docker** & **Docker Compose** (Docker Desktop or Colima)
- **Python 3.12+**
- **Node.js 20+** and **pnpm 12+**

---

## 2. Local Setup Workflow

1. **Clone the repository:**
   ```bash
   git clone https://github.com/rjmdhiraj/microinsight.git
   cd microinsight
   ```

2. **Configure your local environment:**
   ```bash
   cp .env.example .env
   ```

3. **Start the local service stack:**
   ```bash
   make up
   ```
   This boots PostgreSQL, ClickHouse, Redis, Backend, Worker, Frontend, and the OpenTelemetry Collector.

4. **Verify stack health:**
   ```bash
   curl -s http://localhost:8000/readyz
   ```

---

## 3. Testing and Code Quality

Before opening a pull request, ensure all linting, typing, and tests pass:

```bash
# Run backend and integration tests
make test

# Run dependency and container vulnerability audits
make audit

# Run frontend lint and tests
cd frontend
pnpm run lint
pnpm exec tsc --noEmit
pnpm test
```

---

## 4. Architectural Rules

- **Multi-Tenant Isolation**: Every database query touching tenant data must enforce PostgreSQL Row-Level Security (`app.current_org_id`). Never bypass backend authorization.
- **Explainable Anomaly & RCA**: Algorithms must follow the formal specifications in `docs/RCA.md`. Never fabricate synthetic anomalies without proper labeling.
- **Zero Secrets**: Do not commit secrets, tokens, or live production keys. Always use `.env` (gitignored).

---

## 5. Pull Request Guidelines

1. Create a feature branch from `main`:
   ```bash
   git checkout -b feat/your-feature-name
   ```
2. Commit your changes using conventional commit messages (`feat: ...`, `fix: ...`, `docs: ...`, `test: ...`).
3. Open a Pull Request against `main`. Automated CI checks (Code Quality, Security Audits, and Test Suite) along with CodeRabbit reviews will run automatically.
