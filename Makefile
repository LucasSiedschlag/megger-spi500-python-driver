PYTHON ?= python3
SRC := spi500_client tests tools
DIST_DIR := dist

.PHONY: help install-dev test lint format typecheck check build clean clean-build \
	bench-50a bench-100a bench-460a-trip bench-1000a-trip

help:
	@echo "Targets:"
	@echo "  install-dev       Install package with dev dependencies"
	@echo "  test              Run unit tests"
	@echo "  lint              Run ruff checks"
	@echo "  format            Run ruff formatter"
	@echo "  typecheck         Run mypy"
	@echo "  check             Run test, lint, and typecheck"
	@echo "  build             Build a wheel into dist/"
	@echo "  clean             Remove generated artifacts"

install-dev:
	$(PYTHON) -m pip install -e .[dev]

test:
	$(PYTHON) -m unittest discover -s tests -v

lint:
	$(PYTHON) -m ruff check $(SRC)

format:
	$(PYTHON) -m ruff format $(SRC)
	$(PYTHON) -m ruff check --fix $(SRC)

typecheck:
	$(PYTHON) -m mypy

check: test lint typecheck

clean-build:
	rm -rf build $(DIST_DIR) *.egg-info

build: clean-build
	$(PYTHON) -m pip wheel --no-deps --no-build-isolation -w $(DIST_DIR) .

clean: clean-build
	rm -rf .mypy_cache .ruff_cache .pytest_cache
	find . -type d -name __pycache__ -prune -exec rm -rf {} +
