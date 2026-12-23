# Shortcuts for systems with make. On Windows, run the commands directly.
.PHONY: setup demo serve check sweep reports

setup:
	uv sync

demo:
	uv run proof-before-autonomy demo

serve:
	uv run proof-before-autonomy serve

check:
	uv run python scripts/check.py

sweep:
	cd tests/ui && npm ci && npx playwright-core install chromium && uv run node sweep.mjs --screenshots

reports:
	uv run proof-before-autonomy write-reports
