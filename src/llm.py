"""Groq chat client: JSON ranking, parse, and id checks."""

from __future__ import annotations

import json
import logging
import re
from typing import Any

from openai import (
    APIConnectionError,
    APIStatusError,
    APITimeoutError,
    AuthenticationError,
    OpenAI,
    PermissionDeniedError,
    RateLimitError,
)
from pydantic import ValidationError

from src import config
from src.models import Candidate, LLMRecommendationItem, LLMResponse, RecommendationCard

logger = logging.getLogger(__name__)

_FENCE_OPEN = re.compile(r"^```(?:json)?\s*", re.IGNORECASE)
_FENCE_CLOSE = re.compile(r"\s*```$")


class LLMError(Exception):
    """A Groq failure identified only by category."""

    def __init__(self, category: str) -> None:
        self.category = category
        super().__init__(category)


def api_key() -> str:
    return (config.LLM_API_KEY or "").strip()


def has_api_key() -> bool:
    return bool(api_key())


def base_url() -> str:
    return (config.LLM_BASE_URL or config.DEFAULT_LLM_BASE_URL).strip() or config.DEFAULT_LLM_BASE_URL


def model_name() -> str:
    return (config.LLM_MODEL or config.DEFAULT_LLM_MODEL).strip() or config.DEFAULT_LLM_MODEL


def _strip_fences(text: str) -> str:
    stripped = text.strip()
    if stripped.startswith("```"):
        stripped = _FENCE_OPEN.sub("", stripped)
        stripped = _FENCE_CLOSE.sub("", stripped)
    return stripped.strip()


def extract_json_object(text: str) -> dict[str, Any]:
    """Parse a JSON object, stripping fences and surrounding prose once."""
    cleaned = _strip_fences(text)
    try:
        parsed = json.loads(cleaned)
        if isinstance(parsed, dict):
            return parsed
    except json.JSONDecodeError:
        pass

    start = cleaned.find("{")
    end = cleaned.rfind("}")
    if start == -1 or end == -1 or end <= start:
        raise LLMError("unparseable")
    try:
        parsed = json.loads(cleaned[start : end + 1])
    except json.JSONDecodeError as exc:
        raise LLMError("unparseable") from exc
    if not isinstance(parsed, dict):
        raise LLMError("unparseable")
    return parsed


def parse_llm_response(text: str) -> LLMResponse:
    payload = extract_json_object(text)
    raw_items = payload.get("recommendations", [])
    items: list[LLMRecommendationItem] = []
    if isinstance(raw_items, list):
        for raw in raw_items:
            if not isinstance(raw, dict):
                continue
            try:
                items.append(LLMRecommendationItem.model_validate(raw))
            except ValidationError:
                continue
    summary = payload.get("summary", "")
    try:
        return LLMResponse.model_validate({"summary": summary, "recommendations": items})
    except ValidationError as exc:
        raise LLMError("unparseable") from exc


def select_recommendations(
    response: LLMResponse,
    candidates: list[Candidate],
    limit: int,
) -> list[tuple[Candidate, str]]:
    """Keep the first valid occurrence of each known id. Ignore model-authored facts."""
    by_id = {card.id: card for card in candidates}
    selected: list[tuple[Candidate, str]] = []
    seen: set[str] = set()
    for item in response.recommendations:
        restaurant_id = item.id.strip()
        explanation = item.explanation.strip()
        if not restaurant_id or not explanation:
            continue
        if restaurant_id not in by_id or restaurant_id in seen:
            continue
        seen.add(restaurant_id)
        selected.append((by_id[restaurant_id], explanation))
        if len(selected) >= limit:
            break
    return selected


def cards_from_selection(selected: list[tuple[Candidate, str]]) -> list[RecommendationCard]:
    cards: list[RecommendationCard] = []
    for rank, (candidate, explanation) in enumerate(selected, start=1):
        cards.append(
            RecommendationCard(
                rank=rank,
                id=candidate.id,
                name=candidate.name,
                location=candidate.location,
                cuisines=candidate.cuisines,
                cost_for_two=candidate.cost_for_two,
                rating=candidate.rating,
                votes=candidate.votes,
                rest_type=candidate.rest_type,
                online_order=candidate.online_order,
                book_table=candidate.book_table,
                dish_liked=candidate.dish_liked,
                listed_in_type=candidate.listed_in_type,
                explanation=explanation,
            )
        )
    return cards


def _message_text(content: object) -> str:
    if content is None:
        return ""
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts: list[str] = []
        for item in content:
            if isinstance(item, str):
                parts.append(item)
            elif isinstance(item, dict) and item.get("type") == "text":
                parts.append(str(item.get("text", "")))
            else:
                text = getattr(item, "text", None)
                if text:
                    parts.append(str(text))
        return "".join(parts)
    return str(content)


def _json_mode_rejected(exc: APIStatusError) -> bool:
    if exc.status_code != 400:
        return False
    detail = str(exc).casefold()
    return "response_format" in detail or "json_object" in detail or "json mode" in detail


def _client() -> OpenAI:
    key = api_key()
    if not key:
        raise LLMError("missing_key")
    # Own the retry policy here. The SDK default would retry again on 429 and 5xx.
    return OpenAI(
        api_key=key,
        base_url=base_url(),
        timeout=config.LLM_TIMEOUT_SECONDS,
        max_retries=0,
    )


def _chat(messages: list[dict[str, str]], *, json_mode: bool) -> str:
    kwargs: dict[str, Any] = {
        "model": model_name(),
        "messages": messages,
        "temperature": config.LLM_TEMPERATURE,
    }
    if json_mode:
        kwargs["response_format"] = {"type": "json_object"}
    if "gpt-oss" in model_name():
        kwargs["extra_body"] = {
            "reasoning_effort": "low",
            "include_reasoning": False,
        }
    completion = _client().chat.completions.create(**kwargs)
    if not completion.choices:
        raise LLMError("unparseable")
    return _message_text(completion.choices[0].message.content)


def complete_ranking(messages: list[dict[str, str]]) -> LLMResponse:
    """Call Groq and return a parsed ranking. Raises LLMError on failure."""
    json_mode = True
    retried = False
    json_retry_used = False

    while True:
        try:
            content = _chat(messages, json_mode=json_mode)
            if not content.strip():
                raise LLMError("unparseable")
            return parse_llm_response(content)
        except LLMError as exc:
            if exc.category == "unparseable" and not retried:
                retried = True
                logger.warning("Groq ranking retry after unparseable body")
                continue
            logger.warning("Groq ranking failed: %s", exc.category)
            raise
        except (AuthenticationError, PermissionDeniedError) as exc:
            logger.warning("Groq ranking failed: auth")
            raise LLMError("auth") from exc
        except RateLimitError as exc:
            if not retried:
                retried = True
                logger.warning("Groq ranking retry after rate limit")
                continue
            logger.warning("Groq ranking failed: rate_limit")
            raise LLMError("rate_limit") from exc
        except APITimeoutError as exc:
            if not retried:
                retried = True
                logger.warning("Groq ranking retry after timeout")
                continue
            logger.warning("Groq ranking failed: timeout")
            raise LLMError("timeout") from exc
        except APIConnectionError as exc:
            logger.warning("Groq ranking failed: connection")
            raise LLMError("connection") from exc
        except APIStatusError as exc:
            if json_mode and not json_retry_used and _json_mode_rejected(exc):
                json_mode = False
                json_retry_used = True
                logger.warning("Groq ranking retry without JSON object mode")
                continue
            if exc.status_code == 429 or exc.status_code >= 500:
                if not retried:
                    retried = True
                    logger.warning("Groq ranking retry after HTTP %s", exc.status_code)
                    continue
                category = "rate_limit" if exc.status_code == 429 else "server"
                logger.warning("Groq ranking failed: %s", category)
                raise LLMError(category) from exc
            if exc.status_code in (401, 403):
                logger.warning("Groq ranking failed: auth")
                raise LLMError("auth") from exc
            logger.warning("Groq ranking failed: http_%s", exc.status_code)
            raise LLMError(f"http_{exc.status_code}") from exc
