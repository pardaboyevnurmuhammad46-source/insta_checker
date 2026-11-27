.PHONY: lint loadtest loadtest-bitta loadtest-up loadtest-down benchmark-stats e2e test build up down restart logs status connect check-ig run-local worker-local beat-local frontend-dev test-local

# --- Kod sifati ---
lint:
	./venv/bin/ruff check .

# --- Yuk testi (mock rejimga o'zi o'tadi va oxirida qaytaradi) ---
loadtest:         # rejimlar ro'yxati: ./loadtest.sh (bitta, aralash, sigim, video, verify, benchmark, real)
	./loadtest.sh

loadtest-bitta:   # bitta odam, 12 qadam
	./loadtest.sh bitta

loadtest-up:      # alohida test stack'i (http://localhost:8090), asosiy saytga tegmaydi
	docker compose -f docker-compose.loadtest.yml build web && docker compose -f docker-compose.loadtest.yml up -d

loadtest-down:    # test stack'ini bazasi bilan birga o'chirish
	docker compose -f docker-compose.loadtest.yml down -v

benchmark-stats:  # statistika tekshiruvi benchmark'i: 100k post, beat ishlagan holda
	./loadtest.sh benchmark

# --- Docker boshqaruvi ---
e2e:
	docker compose --profile e2e run --rm newman

test:
	docker compose exec web python manage.py test

build:
	docker compose build

up:
	docker compose up -d

down:
	docker compose down

restart:
	docker compose restart

logs:
	docker compose logs -f

status:
	docker compose ps

check-ig:
	docker compose exec web python manage.py check_instagram

connect:
	docker compose exec web python manage.py connect_instagram $(filter-out $@,$(MAKECMDGOALS))

# --- Terminalda bevosita (Local / Docker'siz) ishlatish ---
run-local:
	./venv/bin/python manage.py runserver 8000

worker-local:
	./venv/bin/celery -A config worker -l info --concurrency 4

beat-local:
	./venv/bin/celery -A config beat -l info

frontend-dev:
	cd frontend && npm run dev

test-local:
	./venv/bin/python manage.py test tracker

%:
	@:

