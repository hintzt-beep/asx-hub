"""AI helper for the Coach (Claude Sonnet 5.5). The only AI in Iron Paw: the scanner and risk check are plain rules.

Paper money only. The key comes from the ANTHROPIC_API_KEY env var. Every reply is constrained to a JSON schema.
"""
import json
import os

import anthropic

COACH_MODEL = "claude-sonnet-5-5"


def _client():
    if not os.environ.get("ANTHROPIC_API_KEY"):
        raise RuntimeError("ANTHROPIC_API_KEY is not set")
    return anthropic.Anthropic(timeout=60.0, max_retries=2)


def _json_reply(response):
    if response.stop_reason == "refusal":
        raise RuntimeError("the model declined to answer")
    text = next((b.text for b in response.content if b.type == "text"), "")
    return json.loads(text)


def coach_json(system, payload, schema, max_tokens=16000):
    """One Coach call with a JSON-schema reply. Raises on any failure (the caller reports it, never guesses)."""
    r = _client().beta.messages.create(
        model=COACH_MODEL, max_tokens=max_tokens, system=system,
        messages=[{"role": "user", "content": json.dumps(payload, default=str)}],
        output_config={"effort": "high", "format": {"type": "json_schema", "schema": schema}},
        betas=["server-side-fallback-2026-07-01"], fallbacks="default")
    return _json_reply(r)
