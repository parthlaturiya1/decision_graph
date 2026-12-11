# DecisionGraph developer shortcuts

.PHONY: setup seed demo test ui

RELATE ?= relate
PYTHON ?= python

setup: ## Install dependencies (offline after first pip download)
	$(PYTHON) -m pip install -e ".[dev]"

seed: ## Build the Tidewater fixture and the decisiongraph.rl store from scratch
	$(PYTHON) scripts/build_fixture.py
	$(PYTHON) -m decisiongraph.ingest

demo: seed ## Seed and run the synthetic CLI walkthrough
	$(PYTHON) -m decisiongraph.cli health
	$(PYTHON) -m decisiongraph.cli brief --component auth-sessions
	-$(PYTHON) -m decisiongraph.cli guard --component auth-sessions --plan "Replace session storage with Redis"
	$(PYTHON) -m decisiongraph.cli blast --component checkout

test: ## Run the test suite
	$(PYTHON) -m pytest -q

ui: ## Launch the local 3D graph viewer
	$(PYTHON) -m decisiongraph.web
