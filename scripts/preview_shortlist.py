"""Print Phase 2 shortlists for the match, relaxation, and empty cases.

Run from the project root:

    python scripts/preview_shortlist.py
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.config import BUDGET_MEDIUM_MAX, BUDGET_MEDIUM_MIN
from src.filter import (
    budget_for_cost,
    cuisine_matches,
    filter_restaurants,
    load_restaurants,
    votes_in_range,
)
from src.models import FilterOutcome, Preference

CASES: dict[str, Preference] = {
    "common": Preference(
        location="Indiranagar",
        budget="medium",
        cuisine="Chinese",
        min_rating=3.5,
        additional_preferences="family-friendly",
    ),
    "impossible_cuisine": Preference(
        location="Indiranagar",
        budget="medium",
        cuisine="Martian",
        min_rating=3.5,
    ),
    "empty": Preference(
        location="Kengeri",
        budget="medium",
        cuisine="Chinese",
        min_rating=5.0,
    ),
    "vote_range": Preference(
        location="Indiranagar",
        budget="medium",
        cuisine="Any",
        min_rating=3.5,
        vote_range="1001_plus",
    ),
}


def print_outcome(name: str, preference: Preference, outcome: FilterOutcome) -> None:
    print(f"=== {name} ===")
    print(preference.model_dump())
    print(f"matched_count: {outcome.matched_count}")
    print(f"relaxations: {outcome.relaxations}")
    print(f"candidates: {len(outcome.candidates)}")
    for index, card in enumerate(outcome.candidates, start=1):
        print(
            f"  {index:2d}. {card.id}  {card.name}  |  {card.location}  |  "
            f"{card.cuisines}  |  Rs {card.cost_for_two}  |  "
            f"{card.rating} ({card.votes} votes)  |  score {card.shortlist_score:.3f}"
        )
    print()


def check_common(preference: Preference, outcome: FilterOutcome) -> list[str]:
    errors: list[str] = []
    if not 1 <= len(outcome.candidates) <= 12:
        errors.append(f"expected 1-12 cards, got {len(outcome.candidates)}")
    if outcome.relaxations:
        errors.append(f"expected no relaxation, got {outcome.relaxations}")
    if outcome.matched_count < len(outcome.candidates):
        errors.append("matched_count is smaller than the shortlist")
    for card in outcome.candidates:
        if card.location != preference.location:
            errors.append(f"{card.id} location {card.location!r} is outside {preference.location}")
        if not (BUDGET_MEDIUM_MIN <= card.cost_for_two <= BUDGET_MEDIUM_MAX):
            errors.append(f"{card.id} cost {card.cost_for_two} is outside the medium band")
        if budget_for_cost(card.cost_for_two) != "medium":
            errors.append(f"{card.id} is not in the medium budget band")
        if card.rating < preference.min_rating:
            errors.append(f"{card.id} rating {card.rating} is below {preference.min_rating}")
        if not cuisine_matches(card.cuisines, preference.cuisine):
            errors.append(f"{card.id} cuisines {card.cuisines!r} do not match {preference.cuisine}")
    return errors


def check_impossible_cuisine(preference: Preference, outcome: FilterOutcome) -> list[str]:
    errors: list[str] = []
    if "cuisine" not in outcome.relaxations:
        errors.append(f"expected cuisine to be dropped, got {outcome.relaxations}")
    if outcome.relaxations[:1] != ["cuisine"]:
        errors.append("cuisine must be the first relaxation")
    if not outcome.candidates:
        errors.append("expected a non-empty shortlist after dropping cuisine")
    for card in outcome.candidates:
        if card.location != preference.location:
            errors.append(f"{card.id} location {card.location!r} is outside {preference.location}")
        if card.rating < preference.min_rating:
            errors.append(f"{card.id} rating {card.rating} is below {preference.min_rating}")
        if "budget" not in outcome.relaxations and not (
            BUDGET_MEDIUM_MIN <= card.cost_for_two <= BUDGET_MEDIUM_MAX
        ):
            errors.append(f"{card.id} left the original budget before budget was widened")
    return errors


def check_vote_range(preference: Preference, outcome: FilterOutcome) -> list[str]:
    errors: list[str] = []
    if not outcome.candidates:
        errors.append("expected a non-empty shortlist for the popular vote range")
    if outcome.relaxations:
        errors.append(f"expected no relaxation, got {outcome.relaxations}")
    for card in outcome.candidates:
        if not votes_in_range(card.votes, preference.vote_range):
            errors.append(f"{card.id} votes {card.votes} are outside {preference.vote_range}")
        if card.location != preference.location:
            errors.append(f"{card.id} location {card.location!r} is outside {preference.location}")
        if card.rating < preference.min_rating:
            errors.append(f"{card.id} rating {card.rating} is below {preference.min_rating}")
    return errors


def check_empty(_preference: Preference, outcome: FilterOutcome) -> list[str]:
    errors: list[str] = []
    if outcome.candidates:
        errors.append(f"expected an empty shortlist, got {len(outcome.candidates)} cards")
    if outcome.matched_count != 0:
        errors.append(f"expected matched_count 0, got {outcome.matched_count}")
    expected = ["cuisine", "budget", "location"]
    if outcome.relaxations != expected:
        errors.append(f"expected relaxations {expected}, got {outcome.relaxations}")
    return errors


CHECKS = {
    "common": check_common,
    "impossible_cuisine": check_impossible_cuisine,
    "empty": check_empty,
    "vote_range": check_vote_range,
}


def run_case(name: str, table) -> bool:
    preference = CASES[name]
    outcome = filter_restaurants(preference, frame=table)
    print_outcome(name, preference, outcome)
    errors = CHECKS[name](preference, outcome)
    if errors:
        print(f"CHECK FAILED: {name}")
        for error in errors:
            print(f"  - {error}")
        print()
        return False
    print(f"CHECK PASSED: {name}")
    print()
    return True


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Preview Phase 2 shortlists.")
    parser.add_argument(
        "--case",
        choices=["all", *CASES],
        default="all",
        help="Which preference to run. Default runs all Phase 2 checks.",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    table = load_restaurants()
    names = list(CASES) if args.case == "all" else [args.case]
    passed = all(run_case(name, table) for name in names)
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
