.PHONY: capture changes lint test
capture:
	uv run python -m trial_watch capture
changes:
	uv run python -m trial_watch changes
lint:
	uv run ruff check .
	uv run ruff format --check .
test:
	uv run pytest -q
