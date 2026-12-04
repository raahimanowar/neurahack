PYTEST_K := $(if $(K),-k "$(K)")

.PHONY: env up health logs reset replay-a replay-b replay-c replay-d replay-e invalid clock test loadtest observe down clean help

help:
	@echo "make env | up | health | logs | reset | replay-a..e | invalid | clock [T=iso] | test [K=pattern] | loadtest | observe | down | clean"

env:
	@if [ ! -f .env ]; then \
		cp .env.example .env; \
		ADMIN=$$(openssl rand -hex 16 2>/dev/null || python3 -c 'import secrets;print(secrets.token_hex(16))' 2>/dev/null || od -An -tx1 -N16 /dev/urandom | tr -d ' \n'); \
		GRAF=$$(openssl rand -hex 16 2>/dev/null || python3 -c 'import secrets;print(secrets.token_hex(16))' 2>/dev/null || od -An -tx1 -N16 /dev/urandom | tr -d ' \n'); \
		sed -i.bak -e "s|^ADMIN_TOKEN=.*|ADMIN_TOKEN=$$ADMIN|" -e "s|^GRAFANA_ADMIN_PASSWORD=.*|GRAFANA_ADMIN_PASSWORD=$$GRAF|" .env; \
		rm -f .env.bak; \
		echo "created .env with random ADMIN_TOKEN and GRAFANA_ADMIN_PASSWORD"; \
	fi

up: env
	docker compose up -d --build

health:
	curl -s localhost:8000/health

logs:
	docker compose logs -f app

reset:
	docker compose exec app python -m app.cli reset

replay-a:
	docker compose exec app python -m app.cli replay a

replay-b:
	docker compose exec app python -m app.cli replay b

replay-c:
	docker compose exec app python -m app.cli replay c

replay-d:
	docker compose exec app python -m app.cli replay d

replay-e:
	docker compose exec app python -m app.cli replay e

invalid:
	docker compose exec app python -m app.cli ingest /data_pack/samples/invalid_ingest.csv

clock:
	docker compose exec app python -m app.cli clock $(T)

test:
	docker compose exec app python -m pytest -q $(PYTEST_K)

loadtest:
	docker compose --profile test run --rm loadtest
	python -m loadtest.run --render loadtest/results/results.json --markdown docs/LOADTEST.md

observe:
	docker compose --profile observe up -d

down:
	docker compose down

clean:
	docker compose down -v
