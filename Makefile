.PHONY: up down test lint audit clean

PYTHON ?= .venv/bin/python3
PYTEST ?= .venv/bin/pytest
PIP_AUDIT ?= .venv/bin/pip-audit

up:
	@if command -v docker >/dev/null 2>&1; then \
		echo "Starting MicroInsight stack via Docker Compose..."; \
		docker compose up -d; \
	else \
		echo "ERROR: Docker is not installed or not in PATH (docker command not found)."; \
		echo "Please install Docker Desktop or Colima to run the containerized stack."; \
		exit 1; \
	fi

down:
	@if command -v docker >/dev/null 2>&1; then \
		docker compose down; \
	else \
		echo "Docker not available."; \
	fi

test:
	@echo "Running MicroInsight Test Suite..."
	@$(PYTEST) tests/ -v
	@echo "All tests passed successfully."

audit:
	@echo "Running pip-audit on backend dependencies..."
	@$(PIP_AUDIT) -r backend/requirements.txt
	@echo "Running npm audit on frontend dependencies..."
	@cd frontend && npm audit

clean:
	@find . -type d -name "__pycache__" -exec rm -rf {} + 2>/dev/null || true
	@find . -type f -name "*.pyc" -delete 2>/dev/null || true
