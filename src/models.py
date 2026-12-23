"""Preference, candidate card, and filter-outcome models."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from src.config import DEFAULT_MIN_RATING, EXTRA_PREFERENCE_CAP

Budget = Literal["low", "medium", "high"]

ANY_LOCATION_LABELS = frozenset(
    {
        "any",
        "any locality",
        "any locality in bangalore",
    }
)
ANY_CUISINE_LABELS = frozenset({"any"})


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

