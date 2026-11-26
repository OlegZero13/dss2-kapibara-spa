import asyncio
import logging
import time
from collections.abc import Awaitable, Callable

import httpx


class LLMBusy(Exception):
    pass


class LLMError(Exception):
    pass


class LLM:
    def __init__(self, base_url: str, api_key: str, timeout: float, concurrency: int, queue_timeout: float):
        self.base_url = base_url
        self.api_key = api_key
        self.queue_timeout = queue_timeout
        self.concurrency = concurrency
        self._sem = asyncio.Semaphore(concurrency)
        self._client = httpx.AsyncClient(timeout=timeout)
        self.waiting = 0
        self.inflight = 0
        self.calls = 0
        self.errors = 0
        self.busy = 0

    async def complete(self, model: str, messages: list[dict], max_tokens: int, temperature: float) -> str:
        self.waiting += 1
        try:
            await asyncio.wait_for(self._sem.acquire(), self.queue_timeout)
        except TimeoutError:
            self.busy += 1
            raise LLMBusy()
        finally:
            self.waiting -= 1
        self.inflight += 1
        try:
            return await self._post(model, messages, max_tokens, temperature)
        finally:
            self.inflight -= 1
            self._sem.release()

    async def _post(self, model: str, messages: list[dict], max_tokens: int, temperature: float) -> str:
        self.calls += 1
        payload = {"model": model, "messages": messages, "max_tokens": max_tokens, "temperature": temperature}
        try:
            r = await self._client.post(
                f"{self.base_url}/chat/completions",
                json=payload,
                headers={"Authorization": f"Bearer {self.api_key}"},
            )
            r.raise_for_status()
            return r.json()["choices"][0]["message"]["content"] or ""
        except (httpx.HTTPError, KeyError, IndexError, ValueError) as e:
            self.errors += 1
            logging.getLogger("kapibara.llm").warning("LLM call failed: %r", e)
            raise LLMError(str(e)) from e

    async def aclose(self) -> None:
        await self._client.aclose()


Responder = Callable[[str, list[dict]], str | Awaitable[str]]


class FakeLLM:
    def __init__(self, responder: Responder):
        self.responder = responder
        self.waiting = 0
        self.inflight = 0
        self.calls = 0
        self.errors = 0
        self.busy = 0
        self.concurrency = 1
        self.log: list[tuple[str, list[dict]]] = []

    async def complete(self, model: str, messages: list[dict], max_tokens: int, temperature: float) -> str:
        self.calls += 1
        self.log.append((model, messages))
        out = self.responder(model, messages)
        if asyncio.iscoroutine(out):
            out = await out
        return out

    async def aclose(self) -> None:
        pass


def now_ms() -> int:
    return int(time.time() * 1000)
