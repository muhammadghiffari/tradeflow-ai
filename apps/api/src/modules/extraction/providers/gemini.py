"""Google Gemini over its REST API. The document leaves this computer."""

import base64

import httpx

from ....config import settings
from ..pages import Page
from .base import ModelProvider, messages

URL = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"


class Gemini(ModelProvider):
    async def ask(self, client: httpx.AsyncClient, page: Page) -> str:
        self.model = settings.GEMINI_MODEL
        system, text = messages(self.doc_type, page)
        part = {"text": text}
        if page.kind == "image":
            part = {"inline_data": {"mime_type": "image/jpeg", "data": base64.b64encode(page.image).decode()}}
        response = await client.post(
            URL.format(model=settings.GEMINI_MODEL),
            headers={"x-goog-api-key": settings.GEMINI_API_KEY.get_secret_value()},  # not in the URL: URLs get logged
            json={
                "system_instruction": {"parts": [{"text": system}]},
                "contents": [{"role": "user", "parts": [part]}],
                "generationConfig": {"temperature": 0, "maxOutputTokens": self.max_tokens, "responseMimeType": "application/json"},
            })
        response.raise_for_status()
        parts = self.answer(response)["candidates"][0]["content"]["parts"]
        return "".join(part.get("text", "") for part in parts if not part.get("thought"))
