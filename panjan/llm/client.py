"""Thin client for a local Ollama server.

Only the chat endpoint is needed for the fallback conversation. Swapping in
llama.cpp, LM Studio, or any OpenAI-compatible server means reimplementing the
two public methods here.
"""

from __future__ import annotations

import logging

import httpx

log = logging.getLogger("panjan.llm")


class LLMClient:
    def __init__(
        self,
        host: str = "http://localhost:11434",
        model: str = "llama3.2:3b",
        temperature: float = 0.6,
        num_predict: int = 200,
        timeout: float = 60.0,
    ):
        self.host = host.rstrip("/")
        self.model = model
        self.temperature = temperature
        self.num_predict = num_predict
        self._client = httpx.Client(timeout=timeout)

    def available(self) -> bool:
        """True if the Ollama server is reachable."""
        try:
            r = self._client.get(f"{self.host}/api/tags", timeout=3.0)
            return r.status_code == 200
        except httpx.HTTPError:
            return False

    def chat(self, prompt: str, system: str = "", history: list[dict] | None = None) -> str:
        """Single-turn chat completion. ``history`` is a list of
        ``{"role": ..., "content": ...}`` messages."""
        messages: list[dict] = []
        if system:
            messages.append({"role": "system", "content": system})
        if history:
            messages.extend(history)
        messages.append({"role": "user", "content": prompt})

        payload = {
            "model": self.model,
            "messages": messages,
            "stream": False,
            "options": {
                "temperature": self.temperature,
                "num_predict": self.num_predict,
            },
        }
        try:
            r = self._client.post(f"{self.host}/api/chat", json=payload)
            r.raise_for_status()
            return r.json()["message"]["content"].strip()
        except httpx.HTTPStatusError as exc:
            # Surface Ollama's actual message (e.g. "model not found, pull it first").
            body = exc.response.text.strip()[:300]
            log.error("LLM HTTP %s from %s: %s", exc.response.status_code,
                      self.model, body)
            if "not found" in body.lower() or exc.response.status_code == 404:
                log.error("Run:  ollama pull %s", self.model)
            return ""
        except (httpx.HTTPError, KeyError) as exc:
            log.error("LLM request failed: %s", exc)
            return ""
