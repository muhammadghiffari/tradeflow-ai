"""olmOCR behind an OpenAI-compatible endpoint. It reads pictures, so typed pages are sent as pictures too."""

import base64

import httpx

from ....config import settings
from ..pages import Page
from .base import MAX_TOKENS, ModelProvider, page_prompt


class Olmocr(ModelProvider):
    def model_for(self, page: Page) -> str:
        if page.kind == "text" and settings.OLMOCR_TYPED_MODEL:  # v2 is better on typed pages only (D10)
            return settings.OLMOCR_TYPED_MODEL
        return settings.OLMOCR_MODEL

    async def ask(self, client: httpx.AsyncClient, page: Page) -> str:
        self.model = self.model_for(page)
        picture = "data:image/jpeg;base64," + base64.b64encode(page.image).decode()
        response = await client.post(settings.OLMOCR_BASE_URL.rstrip("/") + "/chat/completions", json={
            "model": self.model,
            "temperature": 0,
            "max_tokens": MAX_TOKENS,
            # exactly the prompt of the training, picture first: nothing may be added here
            "messages": [{"role": "user", "content": [
                {"type": "image_url", "image_url": {"url": picture}},
                {"type": "text", "text": page_prompt(self.doc_type)},
            ]}],
        })
        response.raise_for_status()
        return self.answer(response)["choices"][0]["message"]["content"]
