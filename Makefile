# Agent Reliability Lab
#
# No install needed: every target runs from src/ via PYTHONPATH.
# `pip install -e .` additionally gives you the `lab` command.

PY ?= /opt/anaconda3/bin/python3
export PYTHONPATH := src

LAB := $(PY) -m arlab

.PHONY: help check lint test eval run metrics taxonomy gate export sample figures docs docs-data cost clean reset

help:
	@echo "make check    lint + tests"
	@echo "make eval     end-to-end smoke test on the stub agent (< 1 min)"
	@echo "make run      a full 5-trial sweep of all three stub profiles"
	@echo "make metrics  pass^k curves and paired comparisons"
	@echo "make taxonomy observed failure-mode distribution"
	@echo "make gate     fit and report the handoff gate"
	@echo "make export   write exports/latest.json"
	@echo "make figures  redraw the tutorial figures from the export"
	@echo "make docs     rebuild the documentation site and README pictures"
	@echo "make docs-data  refresh the numbers in the docs from the run stores"
	@echo "make cost     project what a model-backed sweep would cost"
	@echo "make sample   rewrite the synthetic sample export"
	@echo "make reset    delete the run store and exports"

check: lint test

lint:
	$(PY) -m ruff check src tests
	$(PY) -m ruff format --check src tests

test:
	$(PY) -m pytest

# The smoke test: the whole pipeline on a slice of the suite, no model calls.
eval:
	@rm -rf runs/smoke.sqlite3*
	$(PY) -m arlab --db runs/smoke.sqlite3 tasks
	$(PY) -m arlab --db runs/smoke.sqlite3 run --agent stub-careful --trials 3 --limit 24 --quiet
	$(PY) -m arlab --db runs/smoke.sqlite3 run --agent stub-hasty   --trials 3 --limit 24 --quiet
	$(PY) -m arlab --db runs/smoke.sqlite3 metrics --resamples 2000
	$(PY) -m arlab --db runs/smoke.sqlite3 taxonomy
	$(PY) -m arlab --db runs/smoke.sqlite3 gate --k 3
	$(PY) -m arlab --db runs/smoke.sqlite3 export --out exports/smoke.json
	@echo "\nsmoke test passed"

run:
	$(LAB) run --agent stub-careful  --trials 5
	$(LAB) run --agent stub-hasty    --trials 5
	$(LAB) run --agent stub-stubborn --trials 5

metrics:
	$(LAB) metrics

taxonomy:
	$(LAB) taxonomy

gate:
	$(LAB) gate --k 3 --write

export:
	$(LAB) export

sample:
	$(LAB) export --sample

figures: export
	$(PY) scripts/make_figures.py

docs:
	$(PY) scripts/build_docs.py

# Needs runs/local.sqlite3 and runs/lab.sqlite3, which are not in the repository.
docs-data:
	$(PY) scripts/build_docs_data.py
	$(PY) scripts/build_docs.py

cost:
	$(LAB) cost

reset:
	rm -rf runs exports/latest.json exports/smoke.json

clean: reset
	find . -name __pycache__ -type d -prune -exec rm -rf {} +
	rm -rf .pytest_cache .ruff_cache
