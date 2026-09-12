"""
Day 2 / Session 3 — LLM client. Day 4 / Session 3 — added OpenAI support.

classify_evidence() (src/evidence_classifier.py) depends only on the
LLMClient Protocol below, not on any concrete provider. That keeps the
validation/retry/fallback logic — the actual Session 3 deliverable —
testable with a scripted test double and no API key, while
AnthropicLLMClient / OpenAILLMClient provide two real, interchangeable
paths for actual use. get_default_llm_client() picks whichever one has a
key set in the environment, so callers don't need to hardcode a provider.
"""
from __future__ import annotations

import os
from typing import Protocol


class LLMClient(Protocol):
    def complete(self, system_prompt: str, user_prompt: str) -> str:
        """Return the model's raw text response for one turn."""
        ...


class AnthropicLLMClient:
    """
    Real LLM client backed by the Anthropic API. Requires the `anthropic`
    package and an ANTHROPIC_API_KEY environment variable. The `anthropic`
    import is deferred to __init__ so importing this module doesn't require
    the package to be installed unless this class is actually used.
    """

    def __init__(self, model: str = "claude-sonnet-4-6") -> None:
        api_key = os.environ.get("ANTHROPIC_API_KEY")
        if not api_key:
            raise RuntimeError(
                "ANTHROPIC_API_KEY is not set. Export it before using AnthropicLLMClient, "
                "e.g.: export ANTHROPIC_API_KEY=sk-ant-..."
            )
        try:
            import anthropic
        except ImportError as exc:
            raise RuntimeError(
                "The 'anthropic' package is required for AnthropicLLMClient. "
                "Install it with: pip install anthropic"
            ) from exc

        self._client = anthropic.Anthropic(api_key=api_key)
        self._model = model

    def complete(self, system_prompt: str, user_prompt: str) -> str:
        response = self._client.messages.create(
            model=self._model,
            max_tokens=2000,
            system=system_prompt,
            messages=[{"role": "user", "content": user_prompt}],
        )
        return "".join(block.text for block in response.content if block.type == "text")


class OpenAILLMClient:
    """
    Real LLM client backed by the OpenAI API — the alternative provider for
    whoever is running this without an Anthropic key (Day 4 / Session 3).
    Requires the `openai` package and an OPENAI_API_KEY environment
    variable. Same Protocol as AnthropicLLMClient, so nothing downstream
    (evidence_classifier.py's retry/validation/fallback logic) needs to
    know or care which provider is behind it.

    Default model, timeout, and retry count are deliberately conservative
    for a recruiter-facing batch tool: a bounded per-call timeout, exactly
    one library-level retry beyond the one already built into
    evidence_classifier.py's own retry-on-malformed-JSON logic (so a
    transient network blip doesn't burn the classifier's real retry on
    something that had nothing to do with the response content), and no
    JSON response_format constraint, since the system prompt already
    contracts for a JSON *array*, not the object json_object mode expects.
    """

    def __init__(
        self,
        model: str = "gpt-4o-mini",
        timeout_seconds: float = 30.0,
        max_retries: int = 1,
    ) -> None:
        api_key = os.environ.get("OPENAI_API_KEY")
        if not api_key:
            raise RuntimeError(
                "OPENAI_API_KEY is not set. Export it before using OpenAILLMClient, "
                "e.g.: export OPENAI_API_KEY=sk-..."
            )
        try:
            import openai
        except ImportError as exc:
            raise RuntimeError(
                "The 'openai' package is required for OpenAILLMClient. "
                "Install it with: pip install openai"
            ) from exc

        self._client = openai.OpenAI(api_key=api_key, timeout=timeout_seconds, max_retries=max_retries)
        self._model = model

    def complete(self, system_prompt: str, user_prompt: str) -> str:
        response = self._client.chat.completions.create(
            model=self._model,
            max_tokens=2000,
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
        )
        return response.choices[0].message.content or ""


def get_default_llm_client() -> LLMClient:
    """
    Picks a real provider based on whichever API key is actually set, so
    the rest of the codebase (src/api.py, the regression scripts) doesn't
    need to hardcode one provider. OPENAI_API_KEY is checked first only
    because that's the key actually available for this project's Day 4
    run — this is not a statement that one provider is better than the
    other, just which credential exists in this environment.
    """
    if os.environ.get("OPENAI_API_KEY"):
        return OpenAILLMClient()
    if os.environ.get("ANTHROPIC_API_KEY"):
        return AnthropicLLMClient()
    raise RuntimeError(
        "No LLM API key found. Export one of OPENAI_API_KEY or ANTHROPIC_API_KEY "
        "before running against the real API (or use --scripted for a dry run "
        "where a script supports it)."
    )
