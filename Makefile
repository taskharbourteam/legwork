UV ?= $(HOME)/Library/Python/3.9/bin/uv
.PHONY: run check test lint backup
run:
	$(UV) run python -m groundwork
test:
	$(UV) run pytest -q
lint:
	$(UV) run ruff check src tests
check: lint test
backup:
	@mkdir -p $(HOME)/Groundwork/backups && cp $(HOME)/Groundwork/data/evidence.json $(HOME)/Groundwork/backups/evidence-$$(date +%Y%m%d-%H%M).json && echo "Backed up evidence file"
