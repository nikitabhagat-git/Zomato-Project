"""Filter, rank with Groq, join table facts, and fall back when needed."""

from __future__ import annotations

import pandas as pd

from src.config import DISPLAY_SIZE
from src.filter import filter_restaurants
from src.llm import (
    LLMError,
    cards_from_selection,
    complete_ranking,
    has_api_key,
    select_recommendations,
)
from src.models import (
    Candidate,
    FilterOutcome,
    Preference,
    RecommendationResult,
)
from src.prompt import build_messages

FALLBACK_SUMMARY = (
    "These suggestions follow the filtered order because the language model "
    "did not return a usable ranking."
)


def _cuisine_phrase(cuisines: str) -> str:
    tokens = [part.strip() for part in cuisines.split(",") if part.strip()]
    if not tokens:
        return ""
    if len(tokens) == 1:
        return tokens[0]
    if len(tokens) == 2:
        return f"{tokens[0]} and {tokens[1]}"
    return f"{', '.join(tokens[:-1])}, and {tokens[-1]}"


def fallback_explanation(candidate: Candidate) -> str:
    """One factual sentence built only from table fields."""
    vote_word = "vote" if candidate.votes == 1 else "votes"
    parts = [f"Rated {candidate.rating:.1f} from {candidate.votes} {vote_word}"]
    cuisine = _cuisine_phrase(candidate.cuisines)
    if cuisine:
        parts.append(cuisine)
    cost = f"about ₹{candidate.cost_for_two} for two"
    if candidate.location:
        cost = f"{cost} in {candidate.location}"
    parts.append(cost)
    return ", ".join(parts) + "."


def _sorted_shortlist(candidates: list[Candidate]) -> list[Candidate]:
    return sorted(
        candidates,
        key=lambda card: (-card.shortlist_score, -card.votes, card.id),
    )


def fallback_result(
    outcome: FilterOutcome,
    *,
    api_key_missing: bool,
    reason: str,
) -> RecommendationResult:
    ranked = _sorted_shortlist(outcome.candidates)[:DISPLAY_SIZE]
    selected = [(card, fallback_explanation(card)) for card in ranked]
    return RecommendationResult(
        matched_count=outcome.matched_count,
        relaxations=list(outcome.relaxations),
        summary=FALLBACK_SUMMARY,
        cards=cards_from_selection(selected),
        used_fallback=True,
        api_key_missing=api_key_missing,
        fallback_reason=reason,
    )


def empty_result(outcome: FilterOutcome) -> RecommendationResult:
    return RecommendationResult(
        matched_count=0,
        relaxations=list(outcome.relaxations),
        summary="",
        cards=[],
        used_fallback=False,
        api_key_missing=False,
        fallback_reason="",
    )


def recommend(
    preference: Preference,
    frame: pd.DataFrame | None = None,
) -> RecommendationResult:
    """Return ranked cards for a preference. Filtering stays local; Groq ranks the shortlist."""
    outcome = filter_restaurants(preference, frame=frame)
    if not outcome.candidates:
        return empty_result(outcome)

    if not has_api_key():
        return fallback_result(outcome, api_key_missing=True, reason="missing_key")

    try:
        messages = build_messages(preference, outcome)
        parsed = complete_ranking(messages)
        selected = select_recommendations(parsed, outcome.candidates, DISPLAY_SIZE)
        if not selected:
            return fallback_result(outcome, api_key_missing=False, reason="no_valid_ids")
        return RecommendationResult(
            matched_count=outcome.matched_count,
            relaxations=list(outcome.relaxations),
            summary=parsed.summary,
            cards=cards_from_selection(selected),
            used_fallback=False,
            api_key_missing=False,
            fallback_reason="",
        )
    except LLMError as exc:
        return fallback_result(outcome, api_key_missing=False, reason=exc.category)
