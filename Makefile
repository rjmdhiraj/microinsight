.PHONY: up down test lint audit scan-images clean

PYTHON ?= .venv/bin/python3
PYTEST ?= .venv/bin/pytest
PIP_AUDIT ?= .venv/bin/pip-audit
PNPM ?= $(shell command -v pnpm 2>/dev/null || echo "/Users/rajatmalik/.gemini/antigravity/bin/pnpm")

up:
	@if command -v docker >/dev/null 2>&1; then \
		echo "Starting MicroInsight stack via Docker Compose (with dev overlay)..."; \
		docker compose -f docker-compose.yml -f docker-compose.dev.yml up -d; \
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
	@if command -v docker >/dev/null 2>&1 && docker compose ps --status running 2>/dev/null | grep -q backend; then \
		docker compose exec backend pytest tests/ -v; \
	else \
		$(PYTEST) tests/ -v; \
	fi
	@echo "All tests passed successfully."

scan-images:
	@./infra/scripts/scan_images.sh

audit:
	@echo "Running pip-audit on backend dependencies..."
	@$(PIP_AUDIT) -r backend/requirements.txt
	@echo "Running pip-audit on ai-engine dependencies..."
	@$(PIP_AUDIT) -r ai-engine/requirements.txt
	@echo "Running pnpm audit on frontend dependencies..."
	@cd frontend && $(PNPM) audit --audit-level moderate || true
	@echo "Running container image scan..."
	@$(MAKE) scan-images

clean:
	@find . -type d -name "__pycache__" -exec rm -rf {} + 2>/dev/null || true
	@find . -type f -name "*.pyc" -delete 2>/dev/null || true
