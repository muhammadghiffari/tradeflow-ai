"""One interface for every way to read a document; settings.EXTRACTION_PROVIDER chooses."""

from ....config import settings
from .base import Provider
from .gemini import Gemini
from .ollama import Ollama
from .olmocr import Olmocr
from .stub import Stub


def provider_for(doc_type: str, sha256: str) -> Provider:
    if settings.EXTRACTION_PROVIDER == "stub":
        return Stub(doc_type, sha256)
    return {"gemini": Gemini, "ollama": Ollama, "olmocr": Olmocr}[settings.EXTRACTION_PROVIDER](doc_type)
