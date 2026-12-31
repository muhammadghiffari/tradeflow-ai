"""Private mode: a model on this computer. Text pages go as text; pictures only to a model that can see."""

import base64

import httpx

from ....config import settings
from ..pages import Page
from .base import ModelProvider, Unreadable, json_schema, messages


class Ollama(ModelProvider):
    trust_env = False  # a proxy variable would send the document to that proxy

    async def prepare(self, client: httpx.AsyncClient) -> None:
        """A model with any name can be an alias of a cloud model; Ollama then forwards what it gets."""
        response = await client.post(self._url("/api/show"), json={"model": settings.OLLAMA_MODEL})
        response.raise_for_status()
        about = response.json()
        if about.get("remote_host") or about.get("remote_model"):
            raise Unreadable("provider_not_local")

    async def ask(self, client: httpx.AsyncClient, page: Page) -> str:
        if page.kind == "image" and not settings.OLLAMA_VISION:
            raise Unreadable("no_text_layer")
        self.model = settings.OLLAMA_MODEL
        system, text = messages(self.doc_type, page)
        user = {"role": "user", "content": text}
        if page.kind == "image":
            user = {"role": "user", "content": "Read the picture.", "images": [base64.b64encode(page.image).decode()]}
        response = await client.post(self._url("/api/chat"), json={
            "model": settings.OLLAMA_MODEL,
            "messages": [{"role": "system", "content": system}, user],
            "format": json_schema(self.doc_type),
            "stream": False,
            "keep_alive": "2m",  # long enough for the next page, short because the laptop has 8 GB
            # num_ctx: the default of 4096 would cut a long page without saying so
            "options": {"temperature": 0, "num_ctx": 8192 + self.max_tokens - 2048, "num_predict": self.max_tokens},
        })
        response.raise_for_status()  # also refuses a redirect, which httpx does not follow
        return self.answer(response)["message"]["content"]

    def _url(self, path: str) -> str:
        return settings.OLLAMA_BASE_URL.rstrip("/") + path
