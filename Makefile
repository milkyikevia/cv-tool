PYTHON ?= python
SRC    := app config utils main.py

.PHONY: all lint format test scenarios coverage security

all: lint test

lint:
	$(PYTHON) -m ruff check $(SRC) test

format:
	$(PYTHON) -m ruff format $(SRC) test

test:
	PYTHONPATH=. $(PYTHON) -m pytest test/ -v

scenarios:
	@PYTHONPATH=. $(PYTHON) -m pytest test/ -q -p no:cacheprovider --scenarios

coverage:
	PYTHONPATH=. $(PYTHON) -m coverage run --source=app,config,utils,main -m pytest test/ -q
	$(PYTHON) -m coverage report -m

security:
	$(PYTHON) -m bandit -q -r $(SRC)
	$(PYTHON) -m pip_audit -r requirements.txt
