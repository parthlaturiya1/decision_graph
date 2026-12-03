.PHONY: setup seed demo demo-reset test bench clean

PYTHON ?= $(shell if [ -x .venv/Scripts/python.exe ]; then echo .venv/Scripts/python.exe; elif [ -x .venv/bin/python ]; then echo .venv/bin/python; else echo python3; fi)

setup:
	python -m venv .venv || python3 -m venv .venv
	$(PYTHON) -m pip install -e ".[dev]"

seed:
	@echo "Stub: seed target will be implemented in P1/P2."

demo:
	@echo "Stub: demo target will be implemented in P4."

demo-reset:
	@echo "Stub: demo-reset target will be implemented in P9."

test:
	$(PYTHON) -m pytest

bench:
	@echo "Stub: bench target will be implemented in P8."

clean:
	rm -rf data/*.rl data/fixture .pytest_cache .ruff_cache
