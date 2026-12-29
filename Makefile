SHELL := /bin/sh
ROOT := $(CURDIR)
RUN := $(ROOT)/.run
HA_VERSION ?= 2026.12.4
TSC ?= tsc
NODE ?= node
ifneq ($(HA_VERSION),2026.12.4)
$(error Unsupported fixture target HA_VERSION=$(HA_VERSION))
endif
PY ?= $(RUN)/primary/bin/python
LEGACY_ZIP ?=
TSFLAGS := --target ES2022 --module ES2022 --lib ES2022,DOM --strict --noUnusedLocals --noUnusedParameters --pretty false
TS := frontend/src/running-log.ts
STATIC := custom_components/running_log/static
export TMPDIR := $(RUN)/tmp
export PYTHONPATH := $(ROOT)

.PHONY: check-ready check-tools build brand-assets typecheck lint test-domain test-ha test-ui scale upgrade-check check-build package-check source-check check verify
check-ready:
	@mkdir -p "$(TMPDIR)"

check-tools: check-ready
	@test "$$($(TSC) --version)" = 'Version 6.0.3'
	@case "$$($(NODE) --version)" in v22.24.0|v22.23.2) ;; *) exit 1 ;; esac

build: check-tools
	$(TSC) $(TSFLAGS) --outDir $(STATIC) $(TS)

brand-assets:
	"$(PY)" -B brand/render_local.py

typecheck: check-tools
	$(TSC) $(TSFLAGS) --noEmit $(TS)

lint: check-tools
	"$(PY)" -B tests/lint_source.py
	@set -eu; for file in frontend/test/*.mjs; do $(NODE) --check "$$file"; done
	sh -n ci/verify.sh
	git diff --check

test-domain: check-ready
	"$(PY)" -B -m unittest discover -s tests/domain -v

test-ha: check-ready
	"$(PY)" -B tests/run_ha.py $(HA_VERSION)
	@set -eu; witness=$$(mktemp -d "$(TMPDIR)/restart.XXXXXX"); \
	  "$(PY)" -B tests/restart_probe.py write "$$witness"; \
	  "$(PY)" -B tests/restart_probe.py read "$$witness"

test-ui: check-tools
	$(NODE) --test frontend/test/*.test.mjs

upgrade-check: check-ready
	@set -eu; witness=$$(mktemp -d "$(TMPDIR)/upgrade.XXXXXX"); \
	  "$(PY)" -B tests/upgrade_probe.py prepare "$$witness" "$(LEGACY_ZIP)"; \
	  PYTHONPATH="$$witness/old" "$(PY)" -B tests/restart_probe.py write "$$witness/config"; \
	  "$(PY)" -B tests/upgrade_probe.py upgrade "$$witness"; \
	  "$(PY)" -B tests/restart_probe.py read "$$witness/config"

scale: check-ready
	"$(PY)" -B tests/scale_probe.py

check-build: check-tools
	@mkdir -p "$(RUN)/build" "$(RUN)/artifacts"
	$(TSC) $(TSFLAGS) --outDir "$(RUN)/build" $(TS)
	cmp "$(RUN)/build/running-log.js" $(STATIC)/running-log.js
	cmp "$(RUN)/build/transport.js" $(STATIC)/transport.js

package-check: check-build
	"$(PY)" -B tests/package_check.py --ha-services
	PYTHONPATH="$(ROOT)/tests" "$(PY)" -B tests/install_probe.py

source-check: check-build test-ui
	"$(PY)" -B -S tests/lint_source.py
	@set -eu; witness=$$(mktemp -d "$(TMPDIR)/domain.XXXXXX"); \
	  trap 'rm -r "$$witness"' EXIT; \
	  mkdir -p "$$witness/custom_components/running_log"; \
	  cp custom_components/running_log/domain.py custom_components/running_log/reporting.py "$$witness/custom_components/running_log/"; \
	  cp tests/domain/test_*.py "$$witness/"; \
	  cd "$$witness"; PYTHONPATH= "$(PY)" -B -S -m unittest discover -v
	"$(PY)" -B -S tests/package_check.py
	git diff --exit-code
	git diff --cached --exit-code

check: typecheck test-domain test-ha test-ui package-check

verify:
	$(MAKE) lint check
