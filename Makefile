.PHONY: install seed web cli test test-eval lint format tf-validate clean

PYTHON ?= python3
VENV ?= .venv

install:
	$(PYTHON) -m venv $(VENV)
	$(VENV)/bin/pip install --upgrade pip
	$(VENV)/bin/pip install -e ".[dev]"

seed:
	$(VENV)/bin/python data/seed_bbo_library.py

web:
	$(VENV)/bin/adk web . --port 8000

cli:
	$(VENV)/bin/adk run unwind_coach

test:
	$(VENV)/bin/pytest tests/unit -v

test-eval:
	$(VENV)/bin/pytest tests/eval -v -m eval

lint:
	$(VENV)/bin/ruff check unwind_coach tests data

format:
	$(VENV)/bin/ruff format unwind_coach tests data

tf-validate:
	cd terraform && terraform init -backend=false && terraform validate && terraform fmt -check

clean:
	rm -rf .pytest_cache .ruff_cache .mypy_cache data/*.db data/bbo_vector_index.json
