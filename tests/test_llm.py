import json
from types import SimpleNamespace

import httpx
import pytest

from dealscout.llm import ClaudeLLM, GeminiLLM, LLMError, make_llm
from dealscout.models import Assessment

GOOD = {
    "sub_scores": {"strategic_fit": 30, "financial_capacity": 20, "acquisition_appetite": 10, "timing_signals": 5},
    "reasons": ["Same customers"],
    "risks": [],
    "evidence": ["Bought two fleet apps"],
    "confidence": "medium",
}


def answer(reply):
    """Turn a test reply into an HTTP response: text -> 200, int -> that error status, exception -> raised."""
    if isinstance(reply, Exception):
        raise reply
    if isinstance(reply, int):
        return httpx.Response(reply, json={"error": {"code": reply}})
    return httpx.Response(200, json={"candidates": [{"content": {"parts": [{"text": reply}]}}]})


def gemini(replies, fallback_model=None):
    """A GeminiLLM answered from `replies` in order (the last one repeats). It never really sleeps."""
    calls = []

    def handler(request):
        calls.append({"url": str(request.url), **json.loads(request.content)})
        return answer(replies[min(len(calls), len(replies)) - 1])

    llm = GeminiLLM(
        api_key="test-key",
        model="main-model",
        fallback_model=fallback_model,
        http=httpx.Client(transport=httpx.MockTransport(handler)),
        sleep=lambda seconds: None,
    )
    return llm, calls


def test_gemini_returns_a_validated_assessment():
    llm, calls = gemini([json.dumps(GOOD)])
    result = llm.assess("system", "prompt")
    assert isinstance(result, Assessment)
    assert result.sub_scores.total == 65
    assert len(calls) == 1
    assert calls[0]["generationConfig"]["responseMimeType"] == "application/json"
    assert calls[0]["systemInstruction"]["parts"][0]["text"] == "system"


def test_gemini_retries_once_when_the_json_is_invalid():
    llm, calls = gemini(["not json", json.dumps(GOOD)])
    llm.assess("system", "prompt")
    assert len(calls) == 2
    assert "not valid" in calls[1]["contents"][-1]["parts"][0]["text"]


def test_gemini_gives_up_after_one_retry():
    llm, calls = gemini(["nope", "still nope"])
    with pytest.raises(LLMError):
        llm.assess("system", "prompt")
    assert len(calls) == 2


def test_gemini_does_not_retry_a_bad_request():
    llm, calls = gemini([400])
    with pytest.raises(LLMError, match="400"):
        llm.assess("system", "prompt")
    assert len(calls) == 1


def test_gemini_retries_busy_rate_limited_and_timed_out_calls():
    llm, calls = gemini([503, 429, httpx.ReadTimeout("slow"), json.dumps(GOOD)])
    llm.assess("system", "prompt")
    assert len(calls) == 4  # 3 transient failures, then success on the same model
    assert all("main-model" in c["url"] for c in calls)


def test_gemini_gives_up_when_the_model_stays_busy():
    llm, calls = gemini([503])
    with pytest.raises(LLMError, match="503"):
        llm.assess("system", "prompt")
    assert len(calls) == 4  # first try + 3 retries


def test_gemini_switches_to_the_fallback_model_when_the_main_one_stays_busy():
    calls = []

    def handler(request):
        calls.append(str(request.url))
        return answer(503 if "main-model" in str(request.url) else json.dumps(GOOD))

    llm = GeminiLLM(
        api_key="test-key",
        model="main-model",
        fallback_model="backup-model",
        http=httpx.Client(transport=httpx.MockTransport(handler)),
        sleep=lambda seconds: None,
    )
    assert llm.assess("system", "prompt").sub_scores.total == 65
    assert "backup-model" in calls[-1]
    assert sum("main-model" in url for url in calls) == 4


def claude_returning(response):
    calls = []

    def parse(**kwargs):
        calls.append(kwargs)
        return response

    client = SimpleNamespace(beta=SimpleNamespace(messages=SimpleNamespace(parse=parse)))
    return ClaudeLLM(client=client), calls


def test_claude_returns_the_parsed_assessment():
    expected = Assessment.model_validate(GOOD)
    llm, calls = claude_returning(SimpleNamespace(stop_reason="end_turn", parsed_output=expected))
    assert llm.assess("system", "prompt") == expected
    assert calls[0]["output_format"] is Assessment
    assert calls[0]["system"] == "system"


def test_claude_refusal_becomes_an_llm_error():
    refusal = SimpleNamespace(
        stop_reason="refusal",
        parsed_output=None,
        stop_details=SimpleNamespace(category="cyber", explanation="declined"),
    )
    llm, _ = claude_returning(refusal)
    with pytest.raises(LLMError, match="declined"):
        llm.assess("system", "prompt")


def test_make_llm_needs_a_gemini_key(monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    with pytest.raises(LLMError, match="GEMINI_API_KEY"):
        make_llm("gemini")


def test_make_llm_rejects_unknown_providers():
    with pytest.raises(LLMError, match="Unknown provider"):
        make_llm("gpt")
