# One command for the whole guarantee.
#
# This exists because of a specific risk, not for convenience. The disclosure guarantee is
# structural in Python — a frozen dataclass raises if you build a card without deciding — but
# in TypeScript it is a shared component plus a test, and a test nobody runs is decoration.
# Worse, Vite and Vitest TRANSPILE TypeScript without type-checking it, so `tsc --noEmit` is a
# separate gate: verified by mutation, deleting a branch from the block dispatch leaves all 68
# Vitest tests green while `tsc` reports it.
#
#     make test      everything: pytest + tsc + vitest
#     make dev       the API and the React dev server together
#     make goldens   regenerate the shared fixtures after new acceptance runs

# Every recipe runs from the Makefile's own directory. `uv run pytest` only finds the
# project because uv puts the INVOCATION directory on sys.path and pytest resolves rootdir
# from the cwd — so the suite passed from here and collected nothing from `web/`. Pinning
# ROOT is what makes the advertised one-command guarantee true from anywhere.
ROOT := $(patsubst %/,%,$(dir $(abspath $(lastword $(MAKEFILE_LIST)))))

.PHONY: test test-py test-web test-schema test-parity dev api web goldens schema

test: test-py test-schema test-web

# Exhaustive weight-arithmetic parity: ~36k cases against the real TypeScript module. NOT in
# `test` because it costs a few seconds and needs Node type-stripping; run it before a gate.
# The sampled fixture in `test` is the routine guard — it was also, twice, a fixture whose
# cases had been chosen badly enough to stay green through a live divergence. This is the
# check that does not depend on someone having picked the right cases.
test-parity:
	cd $(ROOT) && uv run python scripts/check_basket_parity.py

test-py:
	cd $(ROOT) && uv run pytest -q

# The generated client is only as good as its freshness. `test_the_committed_schema_matches
# _the_live_app` proves the server matches web/openapi.json; this proves web/openapi.json
# matches the CHECKED-IN schema.ts. Without it someone can regenerate the JSON, leave the
# TypeScript stale, and have pytest, tsc and vitest all stay green while the client
# confidently uses the old contract.
# A unique temp file, removed on both paths. A fixed /tmp name lets two worktrees or two
# generator versions overwrite each other's check — unlikely here, but a gate that can be
# corrupted by a concurrent run is not a gate.
test-schema:
	@cd $(ROOT)/web && tmp=$$(mktemp -t schema.check.XXXXXX.ts) && \
	  npx openapi-typescript openapi.json -o $$tmp --silent && \
	  { diff -q $$tmp src/api/schema.ts >/dev/null \
	    || { rm -f $$tmp; echo "schema.ts is stale — run 'make schema'"; exit 1; }; } && \
	  rm -f $$tmp && echo "schema.ts matches openapi.json"

test-web:
	cd $(ROOT)/web && npm run typecheck && npm test

# --workers 1 is required, not a default: the one-turn-per-thread guard and the session
# counters live in one process, so a second worker keeps its own copy and two workers can
# write to the same conversation at once. See api/main.py.
api:
	cd $(ROOT) && uv run uvicorn api.main:app --workers 1 --port 8000

web:
	cd $(ROOT)/web && npm run dev

dev:
	@echo "Run 'make api' and 'make web' in two terminals."
	@echo "The Vite dev server proxies /api to :8000, so the browser sees one origin."

# The server is the source of truth for the client's types. Regenerate after changing any
# Pydantic model in api/schemas.py, or the generated client silently describes the old shape.
schema:
	cd $(ROOT) && uv run python -c "import json; from api.main import app; json.dump(app.openapi(), open('web/openapi.json','w'), indent=2)"
	cd $(ROOT)/web && npm run gen

goldens:
	cd $(ROOT) && uv run python scripts/harvest_view_fixtures.py
