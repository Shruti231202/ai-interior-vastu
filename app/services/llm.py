"""Optional LLM integration (OpenAI-compatible or Ollama).

Both functions return None when the provider is unavailable, so callers always
fall back to the deterministic template path.
"""
from __future__ import annotations

import json
import urllib.error
import urllib.request

from app.core.config import settings
from app.core.logging import get_logger
from app.domain import Intent

log = get_logger(__name__)


def _call_openai(messages: list[dict]) -> str | None:
    if not settings.OPENAI_API_KEY:
        return None
    try:
        from openai import OpenAI

        client = OpenAI(api_key=settings.OPENAI_API_KEY, base_url=settings.OPENAI_BASE_URL)
        resp = client.chat.completions.create(
            model=settings.OPENAI_MODEL, messages=messages, temperature=0.2
        )
        return resp.choices[0].message.content
    except Exception as exc:  # noqa: BLE001
        log.warning("OpenAI call failed: %s", exc)
        return None


def _call_ollama(messages: list[dict]) -> str | None:
    try:
        payload = json.dumps(
            {"model": settings.OLLAMA_MODEL, "messages": messages, "stream": False}
        ).encode()
        req = urllib.request.Request(
            f"{settings.OLLAMA_BASE_URL}/api/chat", data=payload, headers={"Content-Type": "application/json"}
        )
        with urllib.request.urlopen(req, timeout=60) as resp:  # noqa: S310
            data = json.loads(resp.read().decode())
            return data.get("message", {}).get("content")
    except (urllib.error.URLError, TimeoutError, OSError, json.JSONDecodeError) as exc:
        log.info("Ollama unavailable (%s); using template", exc)
        return None


def llm_parse_intent(text: str) -> Intent | None:
    """LLM intent parsing. Returns None if unavailable."""
    from app.modules.scene.intent import parse_intent

    messages = [
        {
            "role": "system",
            "content": (
                "Parse interior-design requirements into JSON with keys "
                '{"style_tags": [..], "actions": [{"type": "restyle|add|remove|rearrange|lighting|vastu", '
                '"targets": ["couch","study table",...]}]}. Respond with JSON only.'
            ),
        },
        {"role": "user", "content": text},
    ]
    if settings.LLM_PROVIDER == "openai":
        content = _call_openai(messages)
    elif settings.LLM_PROVIDER == "ollama":
        content = _call_ollama(messages)
    else:
        content = None
    if not content:
        return None
    try:
        parsed = json.loads(content.strip().lstrip("```json").rstrip("```"))
        intent = parse_intent(text)  # start from rule parse for structure
        intent.style_tags = parsed.get("style_tags", intent.style_tags)
        from app.domain import IntentAction

        actions = []
        for raw in parsed.get("actions", []):
            a = IntentAction(
                type=str(raw.get("type", "restyle")).lower(),
                targets=list(raw.get("targets", [])),
            )
            actions.append(a)
        intent.actions = actions or intent.actions
        return intent
    except (json.JSONDecodeError, ValueError) as exc:
        log.warning("LLM intent parse failed: %s", exc)
        return None


def llm_rewrite_rationale(rationale: str) -> str | None:
    messages = [
        {
            "role": "system",
            "content": "You are an interior-design assistant. Rewrite the given design rationale to be warmer and more concise while keeping every factual claim. Return markdown.",
        },
        {"role": "user", "content": rationale},
    ]
    if settings.LLM_PROVIDER == "openai":
        return _call_openai(messages)
    if settings.LLM_PROVIDER == "ollama":
        return _call_ollama(messages)
    return None
