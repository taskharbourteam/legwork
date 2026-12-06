# Run these from the folder that contains this Makefile. Needs uv: https://docs.astral.sh/uv/
UV ?= uv
DATA ?= $(if $(GROUNDWORK_DATA),$(GROUNDWORK_DATA),$(HOME)/Groundwork/data)
.PHONY: run check test lint backup
run:
	$(UV) run python -m groundwork
test:
	$(UV) run pytest -q
lint:
	$(UV) run ruff check src tests
check: lint test
backup:
	@mkdir -p "$(DATA)/backups" && cp "$(DATA)/evidence.json" "$(DATA)/backups/evidence-$$(date +%Y%m%d-%H%M).json" && echo "Backed up evidence file to $(DATA)/backups"
