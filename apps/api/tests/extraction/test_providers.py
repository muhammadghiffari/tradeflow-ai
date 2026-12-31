import asyncio
import json
import time

import pytest
from pydantic import SecretStr

from src.config import REPO, Settings, settings
from src.modules.extraction.pages import Page
from src.modules.extraction.providers import gemini, provider_for
from src.modules.extraction.schema import KEYS, prompt

from .fake_server import fake_server, ollama

TEXT = Page(1, "B/L No. MAEU-1", b"jpeg-1", "text")
MORE = Page(2, "Vessel EVER GIVEN", b"jpeg-2", "text")
PHOTO = Page(3, "", b"jpeg-3", "image")


@pytest.fixture
def use(monkeypatch):
    def configure(**values):
        for name, value in values.items():
            monkeypatch.setattr(settings, name, value)

    return configure


def extract(*pages, doc_type="bill_of_lading"):
    return asyncio.run(provider_for(doc_type, "0" * 64).extract(list(pages))).fields


def reasons(fields):
    assert {field.value for field in fields.values()} == {None}
    return {field.reason for field in fields.values()}


def test_ollama_gets_the_text_and_a_schema_and_the_answer_keeps_its_page(use):
    def answer(body):
        page_2 = "EVER GIVEN" in body["messages"][1]["content"]
        return json.dumps({"vessel_name": "EVER GIVEN", "total_packages": 480.50} if page_2 else {"bl_number": "MAEU-1"})

    with fake_server(ollama(answer)) as server:
        use(EXTRACTION_PROVIDER="ollama", OLLAMA_BASE_URL=server.url)
        fields = extract(TEXT, MORE)

    assert (fields["bl_number"].value, fields["bl_number"].page) == ("MAEU-1", 1)
    assert (fields["vessel_name"].value, fields["vessel_name"].page) == ("EVER GIVEN", 2)
    assert fields["total_packages"].value == "480.5"  # a JSON number stays text, never a float
    assert fields["voyage_number"].value is None
    [show, first, _] = server.requests
    assert show[1] == {"model": settings.OLLAMA_MODEL}  # nothing of the document before the model is known to be local
    body = first[1]
    assert (body["stream"], body["options"]["temperature"]) == (False, 0)
    assert list(body["format"]["properties"]) == KEYS["bill_of_lading"]
    assert body["messages"][0]["content"].startswith(prompt("bill_of_lading"))
    assert body["messages"][1] == {"role": "user", "content": TEXT.text}


def test_an_alias_of_a_cloud_model_never_gets_the_document(use):
    with fake_server(lambda path, body: (200, {"remote_model": "gpt-oss:120b", "remote_host": "https://ollama.com:443"})) as server:
        use(EXTRACTION_PROVIDER="ollama", OLLAMA_BASE_URL=server.url)
        assert reasons(extract(TEXT)) == {"provider_not_local"}
    assert [path for path, *_ in server.requests] == ["/api/show"]


def test_a_picture_without_a_vision_model(use):
    with fake_server(ollama('{"bl_number": "MAEU-1"}')) as server:
        use(EXTRACTION_PROVIDER="ollama", OLLAMA_BASE_URL=server.url)
        assert reasons(extract(PHOTO)) == {"no_text_layer"}
        assert [path for path, *_ in server.requests] == ["/api/show"]

        mixed = extract(TEXT, PHOTO)
        assert (mixed["bl_number"].value, mixed["vessel_name"].reason) == ("MAEU-1", "no_text_layer")

        use(OLLAMA_VISION=True)
        assert extract(PHOTO)["bl_number"].value == "MAEU-1"
        assert server.requests[-1][1]["messages"][1]["images"] == ["anBlZy0z"]


@pytest.mark.parametrize("provider", ["ollama", "olmocr", "gemini"])
@pytest.mark.parametrize("fault,reason", [
    ((500, {}), "provider_error"), ((404, {"error": "model not found"}), "provider_error"),
    ((302, {}, {"Location": "http://93.184.216.34/"}), "provider_error"), ((200, {"unexpected": 1}), "provider_error"),
    ((200, b"<html>"), "provider_error"), ((200, []), "provider_error"), ((200, None), "provider_error"),
])
def test_a_broken_service_is_a_reason_not_a_crash(provider, fault, reason, use, monkeypatch):
    with fake_server(lambda path, body: fault) as server:
        use(EXTRACTION_PROVIDER=provider, OLLAMA_BASE_URL=server.url, OLMOCR_BASE_URL=server.url, GEMINI_API_KEY=SecretStr("k"))
        monkeypatch.setattr(gemini, "URL", server.url + "/{model}")
        assert reasons(extract(TEXT)) == {reason}


def test_a_slow_model_is_a_timeout(use):
    with fake_server(ollama(lambda body: time.sleep(1.5) or "{}")) as server:
        use(EXTRACTION_PROVIDER="ollama", OLLAMA_BASE_URL=server.url, EXTRACTION_TIMEOUT=0.5)
        started = time.monotonic()
        assert reasons(extract(TEXT, MORE)) == {"provider_timeout"}
        assert time.monotonic() - started < 1.4  # the second page is not tried


@pytest.mark.parametrize("bad", ["sorry, I cannot", "", "[1, 2]", '{"bl_number": "MA', "{" * 100_000, "{" + "[" * 50_000 + "}"], ids=range(6))
def test_an_answer_that_is_not_json_is_asked_for_once_more(bad, use):
    answers = [bad, 'Here it is: ```json\n{"bl_number": "MAEU-1"}\n```']
    with fake_server(ollama(lambda body: answers.pop(0))) as server:
        use(EXTRACTION_PROVIDER="ollama", OLLAMA_BASE_URL=server.url)
        assert extract(TEXT)["bl_number"].value == "MAEU-1"

    with fake_server(ollama(bad)) as server:
        use(OLLAMA_BASE_URL=server.url)
        assert reasons(extract(TEXT)) == {"invalid_json"}
    assert len(server.requests) == 3  # show, and two tries


def test_a_page_that_does_not_fit_is_not_cut_off_silently(use):
    with fake_server(ollama("{}")) as server:
        use(EXTRACTION_PROVIDER="ollama", OLLAMA_BASE_URL=server.url)
        assert reasons(extract(Page(1, "x" * 20_001, b"", "text"))) == {"page_too_long"}


def test_two_pages_that_disagree_need_a_person_and_lists_are_joined(use):
    answers = [{"bl_number": "A-1", "container_numbers": ["MRKU1234567"], "vessel_name": "X"},
               {"bl_number": "A-2", "container_numbers": ["MRKU2345678"], "vessel_name": "X"}]
    with fake_server(ollama(lambda body: json.dumps(answers.pop(0)))) as server:
        use(EXTRACTION_PROVIDER="ollama", OLLAMA_BASE_URL=server.url)
        fields = extract(TEXT, MORE)
    assert (fields["bl_number"].value, fields["bl_number"].reason) == ("A-1", "pages_disagree")
    assert (fields["container_numbers"].value, fields["vessel_name"].reason) == (["MRKU1234567", "MRKU2345678"], None)


def test_olmocr_sends_pictures_and_uses_the_typed_model_only_for_typed_pages(use):
    with fake_server(lambda path, body: (200, {"choices": [{"message": {"content": '{"bl_number": "MAEU-1"}'}}]})) as server:
        use(EXTRACTION_PROVIDER="olmocr", OLMOCR_BASE_URL=server.url + "/v1")
        assert extract(TEXT)["bl_number"].value == "MAEU-1"
        use(OLMOCR_TYPED_MODEL="v2")
        extract(TEXT, PHOTO)

    assert {path for path, *_ in server.requests} == {"/v1/chat/completions"}
    base = "allenai/olmOCR-2-7B-1025"
    assert [body["model"] for _, body, _ in server.requests] == [base, "v2", base]
    picture, text = server.requests[0][1]["messages"][0]["content"]
    assert picture["image_url"]["url"] == "data:image/jpeg;base64,anBlZy0x"
    assert text["text"] == prompt("bill_of_lading")


def test_gemini_keeps_the_key_out_of_the_address(use, monkeypatch):
    answer = {"candidates": [{"content": {"parts": [{"text": "thinking", "thought": True}, {"text": '{"bl_number": "M-1"}'}]}}]}
    with fake_server(lambda path, body: (200, answer)) as server:
        use(EXTRACTION_PROVIDER="gemini", GEMINI_API_KEY=SecretStr("test-key"))
        monkeypatch.setattr(gemini, "URL", server.url + "/{model}:generateContent")
        assert extract(TEXT, PHOTO)["bl_number"].value == "M-1"

    (path, first, headers), (_, second, _) = server.requests
    assert "test-key" not in path and {k.lower(): v for k, v in headers.items()}["x-goog-api-key"] == "test-key"
    assert first["contents"][0]["parts"] == [{"text": TEXT.text}]
    assert second["contents"][0]["parts"][0]["inline_data"]["data"] == "anBlZy0z"


def test_stub_knows_only_its_own_files():
    assert reasons(extract(TEXT)) == {"stub_unknown_document"}


def test_docker_passes_every_extraction_setting_on():
    names = [name for name in Settings.model_fields if name.startswith(("EXTRACTION_", "OLLAMA_", "GEMINI_", "OLMOCR_"))]
    compose = (REPO / "docker-compose.yml").read_text(encoding="utf-8")
    assert len(names) == 10 and [name for name in names if f"    {name}: " not in compose] == []


@pytest.mark.parametrize("rate", [-1, float("inf"), float("nan")])
def test_ocr_cost_inputs_are_finite_and_nonnegative(rate):
    with pytest.raises(ValueError):
        Settings(OCR_INPUT_USD_PER_MILLION=rate)
