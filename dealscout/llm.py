"""LLM providers. Each one takes (system, prompt) and returns a validated Assessment, or raises LLMError."""

import json
import os
import time

import anthropic
import httpx
from pydantic import ValidationError

from .models import Assessment

GEMINI_URL = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
TRANSIENT_STATUS = {429, 500, 502, 503, 504}  # busy, rate-limited or briefly down: worth retrying


class LLMError(Exception):
    """Any provider failure: network, rate limit, refusal or unusable output."""


class _Transient(LLMError):
    """A failure that may go away if we wait and try again."""


class GeminiLLM:
    """Google Gemini over REST (free tier friendly).

    Asks for JSON and validates it with one corrective retry. Busy, rate-limited or timed-out
    calls are retried with backoff, then sent to `fallback_model` if the main model stays busy.
    """

    def __init__(
        self,
        api_key: str,
        model: str = "gemini-3.5-flash",
        fallback_model: str | None = None,
        http: httpx.Client | None = None,
        retries: int = 3,
        sleep=time.sleep,
    ):
        self.api_key = api_key
        self.model = model
        self.fallback_model = fallback_model
        self.name = f"gemini/{model}"
        self.http = http or httpx.Client(timeout=60)
        self.retries = retries
        self.sleep = sleep

    def assess(self, system: str, prompt: str) -> Assessment:
        schema = json.dumps(Assessment.model_json_schema())
        contents = [{"role": "user", "parts": [{"text": f"{prompt}\n\nReply with only a JSON object that matches this JSON schema:\n{schema}"}]}]
        error = None
        for _ in range(2):  # first try + one corrective retry
            text = self._generate(system, contents)
            try:
                return Assessment.model_validate_json(text)
            except ValidationError as exc:
                error = exc
                contents += [
                    {"role": "model", "parts": [{"text": text}]},
                    {"role": "user", "parts": [{"text": f"That reply is not valid for the schema: {str(exc)[:500]}\nReply again with only the corrected JSON object."}]},
                ]
        raise LLMError(f"Gemini returned invalid JSON twice: {str(error)[:300]}")

    def _generate(self, system: str, contents: list) -> str:
        body = {
            "systemInstruction": {"parts": [{"text": system}]},
            "contents": contents,
            "generationConfig": {"responseMimeType": "application/json", "temperature": 0.2},
        }
        models = [self.model] + ([self.fallback_model] if self.fallback_model else [])
        error = None
        for model in models:
            for attempt in range(self.retries + 1):
                try:
                    return self._post(model, body)
                except _Transient as exc:
                    error = exc
                    if attempt < self.retries:
                        self.sleep(2 ** (attempt + 1))  # 2s, 4s, 8s
        raise LLMError(f"Gemini is busy or unreachable after retries ({error})")

    def _post(self, model: str, body: dict) -> str:
        try:
            response = self.http.post(GEMINI_URL.format(model=model), headers={"x-goog-api-key": self.api_key}, json=body)
        except httpx.TransportError as exc:  # timeouts and connection drops
            raise _Transient(f"{model}: {exc!r}") from exc
        if response.status_code in TRANSIENT_STATUS:
            raise _Transient(f"{model} HTTP {response.status_code}")
        if response.is_error:
            raise LLMError(f"Gemini HTTP {response.status_code}: {response.text[:200]}")
        try:
            return response.json()["candidates"][0]["content"]["parts"][0]["text"]
        except (KeyError, IndexError, ValueError) as exc:
            raise LLMError(f"Gemini returned an unexpected response: {exc!r}") from exc


class ClaudeLLM:
    """Anthropic Claude with structured outputs: the SDK validates the reply against Assessment."""

    def __init__(self, model: str = "claude-opus-5-5", client=None):
        self.client = client or anthropic.Anthropic()
        self.model = model
        self.name = f"claude/{model}"

    def assess(self, system: str, prompt: str) -> Assessment:
        try:
            response = self.client.beta.messages.parse(
                model=self.model,
                max_tokens=16000,
                system=system,
                messages=[{"role": "user", "content": prompt}],
                output_format=Assessment,
                betas=["server-side-fallback-2026-07-01"],
                fallbacks="default",  # if a safety classifier declines, the API retries on a fallback model
            )
        except anthropic.APIError as exc:
            raise LLMError(f"Claude request failed: {exc}") from exc
        if response.stop_reason == "refusal":
            details = getattr(response, "stop_details", None)
            raise LLMError(f"Claude declined ({getattr(details, 'category', None)}): {getattr(details, 'explanation', '')}")
        if response.parsed_output is None:
            raise LLMError(f"Claude returned no structured output (stop_reason={response.stop_reason})")
        return response.parsed_output


def make_llm(provider: str | None = None):
    """Pick a provider from the argument or DEALSCOUT_PROVIDER (default: gemini)."""
    provider = (provider or os.getenv("DEALSCOUT_PROVIDER") or "gemini").lower()
    if provider == "gemini":
        key = os.getenv("GEMINI_API_KEY")
        if not key:
            raise LLMError("Set GEMINI_API_KEY in .env (free key: https://aistudio.google.com/apikey)")
        return GeminiLLM(
            key,
            model=os.getenv("GEMINI_MODEL", "gemini-3.5-flash"),
            fallback_model=os.getenv("GEMINI_FALLBACK_MODEL", "gemini-3.5-flash-lite") or None,
        )
    if provider == "claude":
        return ClaudeLLM(model=os.getenv("CLAUDE_MODEL", "claude-opus-5-5"))
    raise LLMError(f"Unknown provider {provider!r}: use 'gemini' or 'claude'")
