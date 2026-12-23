"""Preference, candidate card, and filter-outcome models."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from src.config import (
    DEFAULT_MIN_RATING,
    DEFAULT_VOTE_RANGE,
    EXTRA_PREFERENCE_CAP,
    VOTE_RANGE_BOUNDS,
    VOTE_RANGE_CHOICES,
)

Budget = Literal["low", "medium", "high"]
VoteRange = Literal["any", "0_50", "51_200", "201_500", "501_1000", "1001_plus"]

ANY_LOCATION_LABELS = frozenset(
    {
        "any",
        "any locality",
        "any locality in bangalore",
    }
)
ANY_CUISINE_LABELS = frozenset({"any"})


def _vote_range_lookup() -> dict[str, str]:
    lookup: dict[str, str] = {}
    for key, label in VOTE_RANGE_CHOICES:
        lookup[key] = key
        folded = label.casefold()
        lookup[folded] = key
        lookup[folded.replace("–", "-").replace("—", "-")] = key
    lookup["any number of votes"] = DEFAULT_VOTE_RANGE
    lookup["any votes"] = DEFAULT_VOTE_RANGE
    return lookup


VOTE_RANGE_LOOKUP = _vote_range_lookup()


def _clean_text(value: object) -> str:
    if value is None:
        return ""
    return str(value).strip()


class Preference(BaseModel):
    """Structured dining request collected from the form or a script."""

    location: str = "any"
    budget: Budget
    cuisine: str = "any"
    min_rating: float = Field(default=DEFAULT_MIN_RATING, ge=0, le=5)
    vote_range: VoteRange = DEFAULT_VOTE_RANGE
    additional_preferences: str = ""

    @field_validator("location", mode="before")
    @classmethod
    def normalize_location(cls, value: object) -> str:
        text = _clean_text(value)
        if not text or text.casefold() in ANY_LOCATION_LABELS:
            return "any"
        return text

    @field_validator("cuisine", mode="before")
    @classmethod
    def normalize_cuisine(cls, value: object) -> str:
        text = _clean_text(value)
        if not text or text.casefold() in ANY_CUISINE_LABELS:
            return "any"
        return text

    @field_validator("budget", mode="before")
    @classmethod
    def normalize_budget(cls, value: object) -> object:
        if isinstance(value, str):
            return value.strip().casefold()
        return value

    @field_validator("vote_range", mode="before")
    @classmethod
    def normalize_vote_range(cls, value: object) -> str:
        if value is None:
            return DEFAULT_VOTE_RANGE
        text = _clean_text(value)
        if not text:
            return DEFAULT_VOTE_RANGE
        key = VOTE_RANGE_LOOKUP.get(text) or VOTE_RANGE_LOOKUP.get(text.casefold())
        if key is None:
            folded = text.casefold().replace("–", "-").replace("—", "-")
            key = VOTE_RANGE_LOOKUP.get(folded)
        if key is None or key not in VOTE_RANGE_BOUNDS:
            raise ValueError(
                "vote_range must be one of: "
                + ", ".join(item[0] for item in VOTE_RANGE_CHOICES)
            )
        return key

    @field_validator("additional_preferences", mode="before")
    @classmethod
    def cap_additional_preferences(cls, value: object) -> str:
        text = _clean_text(value)
        return text[:EXTRA_PREFERENCE_CAP]

    @property
    def constrains_location(self) -> bool:
        return self.location != "any"

    @property
    def constrains_cuisine(self) -> bool:
        return self.cuisine != "any"

    @property
    def constrains_votes(self) -> bool:
        return self.vote_range != DEFAULT_VOTE_RANGE


class Candidate(BaseModel):
    """One shortlist card. Facts come from the cleaned table."""

    id: str
    name: str
    location: str
    cuisines: str
    cost_for_two: int
    rating: float
    votes: int
    rest_type: str
    online_order: str
    book_table: str
    dish_liked: str
    listed_in_type: str
    shortlist_score: float = 0.0


class FilterOutcome(BaseModel):
    """Result of filtering and shortlist selection. No model call has run yet."""

    matched_count: int
    relaxations: list[str]
    candidates: list[Candidate]


class LLMRecommendationItem(BaseModel):
    """One ranked item from Groq. Extra fields such as rating are ignored."""

    model_config = ConfigDict(extra="ignore")

    id: str
    explanation: str

    @field_validator("id", "explanation", mode="before")
    @classmethod
    def stringify(cls, value: object) -> str:
        if value is None:
            return ""
        return str(value).strip()


class LLMResponse(BaseModel):
    """Parsed Groq ranking payload."""

    model_config = ConfigDict(extra="ignore")

    summary: str = ""
    recommendations: list[LLMRecommendationItem] = Field(default_factory=list)

    @field_validator("summary", mode="before")
    @classmethod
    def clean_summary(cls, value: object) -> str:
        if value is None:
            return ""
        return str(value).strip()


class RecommendationCard(BaseModel):
    """Display card. Table facts stay on the shortlist row; Groq writes the explanation."""

    rank: int
    id: str
    name: str
    location: str
    cuisines: str
    cost_for_two: int
    rating: float
    votes: int
    rest_type: str
    online_order: str
    book_table: str
    dish_liked: str
    listed_in_type: str
    explanation: str


class RecommendationResult(BaseModel):
    """Output of `recommend`. Empty when filtering found no rows."""

    matched_count: int
    relaxations: list[str]
    summary: str = ""
    cards: list[RecommendationCard] = Field(default_factory=list)
    used_fallback: bool = False
    api_key_missing: bool = False
    fallback_reason: str = ""

