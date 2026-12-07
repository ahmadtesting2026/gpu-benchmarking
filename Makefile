# All targets are offline and free. Nothing here touches Nebius or any paid API.
UV ?= $(shell command -v uv || echo $(HOME)/Library/Python/3.14/bin/uv)
PY := .venv/bin/python
CB := .venv/bin/cbench

.PHONY: setup test mock-run resume-test readiness verify-graders clean-mock dashboard

setup:            ## Python 3.12 venv from the lock file
	$(UV) venv -p 3.12 .venv
	VIRTUAL_ENV=.venv $(UV) pip install -r requirements.lock
	VIRTUAL_ENV=.venv $(UV) pip install --no-deps -e . pytest==9.2.0

test:             ## full offline test suite (mock endpoint, sandbox, resume, finance)
	$(PY) -m pytest tests

mock-run:         ## 40-case MOCK pilot -> reports/sample_MOCK/ (MOCK banner; not benchmark results)
	rm -rf results/mock-sample
	$(CB) mock-run --output-dir results/mock-sample --with-samples

resume-test:      ## interrupt after 12 cases, resume, assert no re-scoring / duplicates
	$(PY) -m pytest tests/test_resume.py -v

verify-graders:   ## gold passes / bad fails for every grader runnable on this host
	$(CB) prepare-images && $(CB) verify-graders

readiness:        ## reports/READINESS.md
	$(CB) verify-manifest >/dev/null && $(CB) readiness

clean-mock:
	rm -rf results/mock-* reports/sample_MOCK

dashboard:        ## HTML dashboard of every run, model, dataset and metric -> reports/dashboard.html
	$(CB) dashboard && open reports/dashboard.html
