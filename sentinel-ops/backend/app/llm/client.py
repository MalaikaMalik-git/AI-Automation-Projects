from dataclasses import dataclass

import httpx

from app.config import settings

TIMEOUT = 60.0


class LLMError(Exception):
    """The model could not be called, or the reply was not usable."""


@dataclass(frozen=True)
class ChatMessage:
    """One turn. role is system, user, or assistant."""

    role: str
    content: str


_AGENTS = {
    "triage": "triage_llm_provider",
    "diagnosis": "diagnosis_llm_provider",
    "remediation": "remediation_llm_provider",
    "customer_impact": "customer_impact_llm_provider",
    "postmortem": "postmortem_llm_provider",
}

_KEYS = {
    "openai": ("openai_api_key", "OPENAI_API_KEY"),
    "anthropic": ("anthropic_api_key", "ANTHROPIC_API_KEY"),
    "gemini": ("gemini_api_key", "GEMINI_API_KEY"),
}


def configured_providers() -> list[tuple[str, str]]:
    """The provider name each agent will use, read from config."""
    return [
        (agent, str(getattr(settings, field)).strip().lower())
        for agent, field in _AGENTS.items()
    ]


def _require_key(provider: str) -> str:
    field, env_name = _KEYS[provider]
    key = getattr(settings, field).strip()
    if not key:
        raise LLMError(f"{env_name} is empty")
    return key


def _check_messages(messages: list[ChatMessage]) -> None:
    if not messages:
        raise LLMError("no messages")
    for message in messages:
        if message.role not in {"system", "user", "assistant"}:
            raise LLMError(f"unknown role {message.role!r}")
        if not message.content.strip():
            raise LLMError("a message is empty")


def _text(content: object) -> str:
    if isinstance(content, str):
        return content.strip()
    if isinstance(content, list):
        parts: list[str] = []
        for part in content:
            if isinstance(part, str):
                parts.append(part)
            elif isinstance(part, dict) and part.get("text"):
                parts.append(str(part["text"]))
        return "\n".join(parts).strip()
    return ""


def _post(url: str, headers: dict[str, str], body: dict) -> dict:
    try:
        response = httpx.post(url, headers=headers, json=body, timeout=TIMEOUT)
    except httpx.HTTPError as exc:
        raise LLMError(f"request failed: {exc}") from exc
    if response.status_code != 200:
        detail = response.text[:300].replace("\n", " ")
        raise LLMError(f"HTTP {response.status_code}: {detail}")
    return response.json()


class OpenAIClient:
    def complete(self, messages: list[ChatMessage], *, max_tokens: int = 256) -> str:
        _check_messages(messages)
        key = _require_key("openai")
        payload = _post(
            "https://api.openai.com/v1/chat/completions",
            {"Authorization": f"Bearer {key}"},
            {
                "model": settings.openai_model,
                "messages": [{"role": message.role, "content": message.content} for message in messages],
                "max_tokens": max_tokens,
            },
        )
        try:
            text = _text(payload["choices"][0]["message"]["content"])
        except (KeyError, IndexError, TypeError) as exc:
            raise LLMError("OpenAI reply had no text") from exc
        if not text:
            raise LLMError("OpenAI reply was empty")
        return text


class AnthropicClient:
    def complete(self, messages: list[ChatMessage], *, max_tokens: int = 256) -> str:
        _check_messages(messages)
        key = _require_key("anthropic")
        system = "\n".join(message.content for message in messages if message.role == "system")
        turns = [
            {"role": message.role, "content": message.content}
            for message in messages
            if message.role != "system"
        ]
        if not turns:
            raise LLMError("Anthropic needs a user message")
        body: dict = {
            "model": settings.anthropic_model,
            "max_tokens": max_tokens,
            "messages": turns,
        }
        if system:
            body["system"] = system
        payload = _post(
            "https://api.anthropic.com/v1/messages",
            {"x-api-key": key, "anthropic-version": "2023-06-01"},
            body,
        )
        text = "\n".join(
            part.get("text", "")
            for part in payload.get("content") or []
            if part.get("type") == "text"
        ).strip()
        if not text:
            raise LLMError("Anthropic reply had no text")
        return text


class GeminiClient:
    def complete(self, messages: list[ChatMessage], *, max_tokens: int = 256) -> str:
        _check_messages(messages)
        key = _require_key("gemini")
        system = "\n".join(message.content for message in messages if message.role == "system")
        contents = []
        for message in messages:
            if message.role == "system":
                continue
            role = "model" if message.role == "assistant" else "user"
            contents.append({"role": role, "parts": [{"text": message.content}]})
        if not contents:
            raise LLMError("Gemini needs a user message")
        body: dict = {
            "contents": contents,
            "generationConfig": {
                "maxOutputTokens": max_tokens,
                "thinkingConfig": {"thinkingLevel": "low"},
            },
        }
        if system:
            body["systemInstruction"] = {"parts": [{"text": system}]}
        payload = _post(
            f"https://generativelanguage.googleapis.com/v1beta/models/{settings.gemini_model}:generateContent",
            {"x-goog-api-key": key},
            body,
        )
        candidates = payload.get("candidates") or []
        parts = (candidates[0].get("content") or {}).get("parts") or [] if candidates else []
        text = "\n".join(
            part.get("text", "")
            for part in parts
            if part.get("text") and not part.get("thought")
        ).strip()
        if not text:
            raise LLMError("Gemini reply had no text")
        return text


_CLIENTS = {
    "openai": OpenAIClient,
    "anthropic": AnthropicClient,
    "gemini": GeminiClient,
}


def client_for(agent: str) -> OpenAIClient | AnthropicClient | GeminiClient:
    """The agent name picks the provider from config. Every client has the same complete method."""
    field = _AGENTS.get(agent)
    if field is None:
        raise LLMError(f"unknown agent {agent!r}")
    provider = str(getattr(settings, field)).strip().lower()
    builder = _CLIENTS.get(provider)
    if builder is None:
        raise LLMError(f"agent {agent} has unknown provider {provider!r}")
    return builder()