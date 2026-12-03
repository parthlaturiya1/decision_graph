# DecisionGraph Makefile (stub targets — filled in across P1-P8)
# One-command offline flow: make setup && make seed && make demo

.PHONY: setup seed demo test bench clean

RELATE ?= relate
PYTHON ?= python

setup: ## Install dependencies (offline after first pip download)
	$(PYTHON) -m pip install --upgrade pip
	$(PYTHON) -m pip install -e .
	$(PYTHON) -m pip install pytest ruff relate-db

seed: ## Build the Tidewater fixture and the decisiongraph.rl store from scratch
	$(PYTHON) scripts/build_fixture.py
	$(PYTHON) -m decisiongraph.ingest

demo: ## Health check, then run the scripted CLI walkthrough
	$(PYTHON) -m decisiongraph.cli health
	$(PYTHON) scripts/demo_run.sh

test: ## Run the test suite
	$(PYTHON) -m pytest -q

bench: ## Print real measured numbers (from scripts/bench.py)
	$(PYTHON) scripts/bench.py

clean: ## Remove generated data and stores
	rm -rf data/decisiongraph.rl data/spike.rl
