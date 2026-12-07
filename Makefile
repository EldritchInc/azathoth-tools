.PHONY: install check tools

install:
	python -m pip install -r requirements-dev.txt

check:
	python -m ruff check .
	python -m ruff format --check .
	python -m mypy tests .github/scripts tools
	python -m pytest
	python .github/scripts/check_tools.py

tools:
	python .github/scripts/embed_tools.py
