# Convenience shortcuts. Run `make help` for the list.
.DEFAULT_GOAL := help
PY := .venv/bin/python

.PHONY: help setup setup-dev models run web text demo docker-build docker-up docker-demo clean

help: ## Show this help
	@grep -E '^[a-zA-Z_-]+:.*?## .*$$' $(MAKEFILE_LIST) \
		| awk 'BEGIN{FS=":.*?## "}{printf "  \033[36m%-14s\033[0m %s\n", $$1, $$2}'

setup: ## Full local setup (deps + audio models + LLM)
	./bootstrap.sh

setup-dev: ## Lightweight setup (no audio, no LLM) for skill/web development
	./bootstrap.sh --no-audio --no-llm

models: ## Download the Polish speech models
	$(PY) -m panjan.setup_models

run: ## Run full voice mode (needs mic/speaker)
	$(PY) run.py

web: ## Run just the web UI -> http://localhost:8080
	$(PY) run.py --web-only

text: ## Chat by typing (no audio hardware)
	$(PY) run.py --text

demo: ## Offline voice pipeline demo (no mic/speaker)
	$(PY) run.py --voice-demo "która godzina"

docker-build: ## Build the Pi-simulation Docker image
	docker compose build

docker-up: ## Start the web UI + Ollama in Docker
	docker compose up -d ollama && docker compose up panjan

docker-demo: ## Run the offline voice demo inside Docker
	docker compose run --rm panjan python run.py --voice-demo "która godzina"

clean: ## Remove venv and downloaded models
	rm -rf .venv models reply.wav
