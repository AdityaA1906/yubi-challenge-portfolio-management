.PHONY: run test benchmark build-frontend

run:
	python -m uvicorn src.api.main:app --host 0.0.0.0 --port 8000

test:
	python -m pytest -v

benchmark:
	python -m scripts.benchmark

build-frontend:
	cd frontend && npm ci && npm run build
