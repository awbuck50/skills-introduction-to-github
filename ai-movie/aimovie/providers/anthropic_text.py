"""Claude as the writers' room: story bible, outline, screenplay and shot breakdown."""
from __future__ import annotations

import json
from typing import Any, Dict, List

import anthropic

from .base import ProviderError

# Opt-in beta: if the safety classifiers decline a request, the API re-runs it on
# Anthropic's recommended fallback model inside the same call instead of failing.
FALLBACK_BETA = "server-side-fallback-2026-07-01"


class AnthropicText:
    def __init__(self, model: str = "claude-opus-5", effort: str = "high"):
        self.name = f"anthropic:{model}"
        self.model = model
        self.effort = effort
        # Credentials resolve from ANTHROPIC_API_KEY / ANTHROPIC_AUTH_TOKEN / `ant auth login`.
        self.client = anthropic.Anthropic()
        self.last_usage: Dict[str, int] = {"input_tokens": 0, "output_tokens": 0}

    # ------------------------------------------------------------------
    def complete(self, system: str, prompt: str, *, max_tokens: int = 16000) -> str:
        message = self._run(system, prompt, max_tokens=max_tokens)
        return _text_of(message)

    def complete_json(self, system: str, prompt: str, schema: Dict[str, Any],
                      *, max_tokens: int = 16000) -> Dict[str, Any]:
        message = self._run(
            system, prompt, max_tokens=max_tokens,
            output_format={"type": "json_schema", "schema": schema},
        )
        text = _text_of(message)
        try:
            return json.loads(text)
        except json.JSONDecodeError as e:
            raise ProviderError(f"model returned invalid JSON: {e}\n{text[:400]}") from e

    # ------------------------------------------------------------------
    def _run(self, system: str, prompt: str, *, max_tokens: int, output_format=None):
        output_config: Dict[str, Any] = {"effort": self.effort}
        if output_format is not None:
            output_config["format"] = output_format
        try:
            # Streaming keeps long screenplay generations clear of HTTP timeouts.
            with self.client.beta.messages.stream(
                model=self.model,
                max_tokens=max_tokens,
                betas=[FALLBACK_BETA],
                fallbacks="default",
                thinking={"type": "adaptive"},
                output_config=output_config,
                # The system prompt (bible, style guide) is identical across a whole
                # production, so cache it and pay full price only once.
                system=[{"type": "text", "text": system,
                         "cache_control": {"type": "ephemeral"}}],
                messages=[{"role": "user", "content": prompt}],
            ) as stream:
                message = stream.get_final_message()
        except anthropic.RateLimitError as e:
            raise ProviderError(f"rate limited by Anthropic: {e.message}") from e
        except anthropic.APIStatusError as e:
            raise ProviderError(f"Anthropic API error {e.status_code}: {e.message}") from e
        except anthropic.APIConnectionError as e:
            raise ProviderError(f"could not reach Anthropic API: {e}") from e

        if message.stop_reason == "refusal":
            details = getattr(message, "stop_details", None)
            why = getattr(details, "explanation", "") if details else ""
            raise ProviderError(f"request refused by every model in the fallback chain: {why}")
        if message.stop_reason == "max_tokens":
            raise ProviderError("response truncated at max_tokens; raise max_tokens and retry")

        usage = message.usage
        self.last_usage = {
            "input_tokens": (usage.input_tokens or 0)
            + (getattr(usage, "cache_read_input_tokens", 0) or 0)
            + (getattr(usage, "cache_creation_input_tokens", 0) or 0),
            "output_tokens": usage.output_tokens or 0,
        }
        return message


def _text_of(message) -> str:
    parts: List[str] = [b.text for b in message.content if b.type == "text"]
    if not parts:
        raise ProviderError(f"no text in response (stop_reason={message.stop_reason})")
    return "".join(parts).strip()
