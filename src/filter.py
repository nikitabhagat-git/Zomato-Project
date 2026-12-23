"""Hard filters, ordered relaxation, and the 12-card shortlist.

This module reads the local Parquet table only. It does not call the network.
"""

from __future__ import annotations

from typing import Iterable

import numpy as np
import pandas as pd

from src.config import (
    BUDGET_HIGH_MIN,
    BUDGET_LOW_MAX,
    BUDGET_MEDIUM_MAX,
    BUDGET_MEDIUM_MIN,
    PARQUET_PATH,
    SHORTLIST_SIZE,
    VOTE_RANGE_BOUNDS,
)
from src.models import Candidate, FilterOutcome, Preference

DISH_LIKED_CARD_LIMIT = 120

CARD_TEXT_FIELDS = (
    "id",
    "name",
    "location",
    "cuisines",
    "rest_type",
    "online_order",
    "book_table",
    "dish_liked",
    "listed_in_type",
)


def load_restaurants(path=PARQUET_PATH) -> pd.DataFrame:
    """Load the cleaned restaurant table from disk."""
    if not path.exists():
        raise FileNotFoundError(
            f"Restaurant table not found at {path}. Run python -m src.preprocess first."
        )
    return pd.read_parquet(path)


def widened_budgets(budget: str) -> frozenset[str]:
    """Allow the chosen band plus one adjacent band."""
    if budget == "low":
        return frozenset({"low", "medium"})
    if budget == "high":
        return frozenset({"medium", "high"})
    return frozenset({"low", "medium", "high"})


def budget_for_cost(cost: int) -> str:
    if cost <= BUDGET_LOW_MAX:
        return "low"
    if cost <= BUDGET_MEDIUM_MAX:
        return "medium"
    return "high"


def cuisine_tokens(value: object) -> list[str]:
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return []
    if isinstance(value, str):
        return [part.strip().casefold() for part in value.split(",") if part.strip()]
    tokens: list[str] = []
    for item in list(value):
        text = str(item).strip().casefold()
        if text:
            tokens.append(text)
    return tokens


def cuisine_matches(value: object, cuisine: str) -> bool:
    """Case-insensitive substring match against each cuisine token."""
    needle = cuisine.strip().casefold()
    if not needle or needle == "any":
        return True
    return any(needle in token for token in cuisine_tokens(value))


def votes_in_range(votes: int, vote_range: str) -> bool:
    """Inclusive vote-range check used by filtering and preview scripts."""
    low, high = VOTE_RANGE_BOUNDS[vote_range]
    if low is not None and votes < low:
        return False
    if high is not None and votes > high:
        return False
    return True


def _vote_mask(votes: pd.Series, vote_range: str) -> pd.Series:
    low, high = VOTE_RANGE_BOUNDS[vote_range]
    mask = pd.Series(True, index=votes.index)
    if low is not None:
        mask &= votes >= low
    if high is not None:
        mask &= votes <= high
    return mask


def _budget_mask(cost: pd.Series, bands: Iterable[str]) -> pd.Series:
    allowed = set(bands)
    mask = pd.Series(False, index=cost.index)
    if "low" in allowed:
        mask |= cost <= BUDGET_LOW_MAX
    if "medium" in allowed:
        mask |= (cost >= BUDGET_MEDIUM_MIN) & (cost <= BUDGET_MEDIUM_MAX)
    if "high" in allowed:
        mask |= cost >= BUDGET_HIGH_MIN
    return mask


def _apply_filters(
    frame: pd.DataFrame,
    *,
    location: str | None,
    cuisine: str | None,
    bands: Iterable[str],
    min_rating: float,
    vote_range: str,
) -> pd.DataFrame:
    mask = frame["rating"] >= min_rating
    mask &= _budget_mask(frame["cost_for_two"], bands)
    mask &= _vote_mask(frame["votes"], vote_range)
    if location is not None:
        mask &= frame["location"] == location
    if cuisine is not None:
        mask &= frame["cuisines_norm"].map(lambda tokens: cuisine_matches(tokens, cuisine))
    return frame.loc[mask]


def _text(value: object) -> str:
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return ""
    return str(value)


def _truncate_dish_liked(value: object) -> str:
    text = _text(value).strip()
    if len(text) <= DISH_LIKED_CARD_LIMIT:
        return text
    return text[:DISH_LIKED_CARD_LIMIT]


def _score_and_rank(matched: pd.DataFrame) -> pd.DataFrame:
    ranked = matched.copy()
    votes = ranked["votes"].clip(lower=0)
    ranked["shortlist_score"] = ranked["rating"] * np.log1p(votes)
    return ranked.sort_values(
        by=["shortlist_score", "votes", "id"],
        ascending=[False, False, True],
        kind="mergesort",
    )


def _to_candidate(row: pd.Series) -> Candidate:
    payload = {field: _text(row.get(field, "")) for field in CARD_TEXT_FIELDS}
    payload["dish_liked"] = _truncate_dish_liked(row.get("dish_liked", ""))
    payload["cost_for_two"] = int(row["cost_for_two"])
    payload["rating"] = float(row["rating"])
    payload["votes"] = int(row["votes"])
    payload["shortlist_score"] = float(row["shortlist_score"])
    return Candidate(**payload)


def filter_restaurants(
    preference: Preference,
    frame: pd.DataFrame | None = None,
) -> FilterOutcome:
    """Filter the table, relax empty results in order, and return at most 12 cards."""
    table = load_restaurants() if frame is None else frame

    location = preference.location if preference.constrains_location else None
    cuisine = preference.cuisine if preference.constrains_cuisine else None
    bands: frozenset[str] = frozenset({preference.budget})
    relaxations: list[str] = []

    matched = _apply_filters(
        table,
        location=location,
        cuisine=cuisine,
        bands=bands,
        min_rating=preference.min_rating,
        vote_range=preference.vote_range,
    )

    if matched.empty and cuisine is not None:
        cuisine = None
        relaxations.append("cuisine")
        matched = _apply_filters(
            table,
            location=location,
            cuisine=cuisine,
            bands=bands,
            min_rating=preference.min_rating,
            vote_range=preference.vote_range,
        )

    if matched.empty:
        bands = widened_budgets(preference.budget)
        relaxations.append("budget")
        matched = _apply_filters(
            table,
            location=location,
            cuisine=cuisine,
            bands=bands,
            min_rating=preference.min_rating,
            vote_range=preference.vote_range,
        )

    if matched.empty and location is not None:
        location = None
        relaxations.append("location")
        matched = _apply_filters(
            table,
            location=location,
            cuisine=cuisine,
            bands=bands,
            min_rating=preference.min_rating,
            vote_range=preference.vote_range,
        )

    if matched.empty:
        return FilterOutcome(matched_count=0, relaxations=relaxations, candidates=[])

    ranked = _score_and_rank(matched)
    shortlist = ranked.head(SHORTLIST_SIZE)
    candidates = [_to_candidate(row) for _, row in shortlist.iterrows()]
    return FilterOutcome(
        matched_count=int(len(matched)),
        relaxations=relaxations,
        candidates=candidates,
    )
