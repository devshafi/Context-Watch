from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import AsyncIterator

import httpx


@dataclass
class RunningModel:
    name: str
    size: int        # total bytes
    size_vram: int   # bytes in VRAM
    num_ctx: int     # context window size configured
    family: str = ""
    parameter_size: str = ""
    quantization: str = ""

    @property
    def size_ram(self) -> int:
        return max(0, self.size - self.size_vram)

    @property
    def vram_gb(self) -> float:
        return self.size_vram / 1024**3

    @property
    def ram_gb(self) -> float:
        return self.size_ram / 1024**3

    @property
    def fully_in_vram(self) -> bool:
        return self.size_ram < self.size * 0.05


@dataclass
class BenchmarkResult:
    tokens_per_sec: float
    prompt_tokens: int
    prompt_eval_ms: float  # ms per prompt token
    load_ms: float


class OllamaClient:
    def __init__(self, base_url: str) -> None:
        self._base = base_url.rstrip("/")
        self._http = httpx.AsyncClient(base_url=self._base, timeout=60.0)

    async def close(self) -> None:
        await self._http.aclose()

    async def running_models(self) -> list[RunningModel]:
        try:
            r = await self._http.get("/api/ps")
            r.raise_for_status()
            data = r.json()
        except Exception:
            return []

        models = []
        for m in data.get("models", []):
            details = m.get("details", {})
            # Ollama ≥0.4 uses "context_length"; older versions use "num_ctx"
            ctx = m.get("context_length") or m.get("num_ctx", 0)
            models.append(RunningModel(
                name=m.get("name", ""),
                size=m.get("size", 0),
                size_vram=m.get("size_vram", 0),
                num_ctx=ctx,
                family=details.get("family", ""),
                parameter_size=details.get("parameter_size", ""),
                quantization=details.get("quantization_level", ""),
            ))
        return models

    async def available_models(self) -> list[str]:
        try:
            r = await self._http.get("/api/tags")
            r.raise_for_status()
            return [m["name"] for m in r.json().get("models", [])]
        except Exception:
            return []

    async def unload_model(self, model: str) -> bool:
        try:
            r = await self._http.post(
                "/api/generate",
                json={"model": model, "keep_alive": 0},
                timeout=10.0,
            )
            return r.status_code == 200
        except Exception:
            return False

    async def benchmark(self, model: str) -> BenchmarkResult | None:
        payload = {
            "model": model,
            "prompt": "Say hello in one word.",
            "stream": True,
            "options": {"num_predict": 10},
        }
        final_chunk: dict = {}
        try:
            async with self._http.stream("POST", "/api/generate", json=payload, timeout=60.0) as resp:
                resp.raise_for_status()
                async for line in resp.aiter_lines():
                    if line.strip():
                        chunk = json.loads(line)
                        final_chunk = chunk
        except Exception:
            return None

        if not final_chunk.get("done"):
            return None

        eval_count = final_chunk.get("eval_count", 0)
        eval_duration = final_chunk.get("eval_duration", 1)  # nanoseconds
        prompt_eval_count = final_chunk.get("prompt_eval_count", 0)
        prompt_eval_duration = final_chunk.get("prompt_eval_duration", 1)
        load_duration = final_chunk.get("load_duration", 0)

        tps = eval_count / (eval_duration / 1e9) if eval_count else 0.0
        prompt_ms_per_tok = (
            (prompt_eval_duration / 1e6) / prompt_eval_count
            if prompt_eval_count else 0.0
        )

        return BenchmarkResult(
            tokens_per_sec=tps,
            prompt_tokens=prompt_eval_count,
            prompt_eval_ms=prompt_ms_per_tok,
            load_ms=load_duration / 1e6,
        )

    async def summarize(self, model: str, messages: list[dict]) -> str | None:
        system_prompt = (
            "You are a conversation summarizer. Produce a detailed summary of the "
            "conversation below, preserving key decisions, code snippets, errors, "
            "and open questions. Be thorough — the summary replaces the full history."
        )
        convo_text = "\n\n".join(
            f"{m['role'].upper()}: {m['content']}" for m in messages
        )
        payload = {
            "model": model,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": f"Summarize this conversation:\n\n{convo_text}"},
            ],
            "stream": False,
        }
        try:
            r = await self._http.post("/api/chat", json=payload, timeout=120.0)
            r.raise_for_status()
            return r.json()["message"]["content"]
        except Exception:
            return None

    async def reachable(self) -> bool:
        try:
            r = await self._http.get("/api/version", timeout=3.0)
            return r.status_code == 200
        except Exception:
            return False
