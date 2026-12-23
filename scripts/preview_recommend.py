"""Run the Phase 3 fixture, fallback, and live Groq ranking checks.

Run from the project root:

    python scripts/preview_recommend.py
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src import config
from src.filter import filter_restaurants, load_restaurants
from src.llm import has_api_key, parse_llm_response, select_recommendations
from src.models import LLMResponse, Preference
from src.prompt import build_messages, requested_count
from src.recommend import FALLBACK_SUMMARY, recommend

COMMON = Preference(
    location="Indiranagar",
    budget="medium",
    cuisine="Chinese",
    min_rating=3.5,
    additional_preferences="family-friendly",
)
EMPTY = Preference(
    location="Kengeri",
    budget="medium",
    cuisine="Chinese",
    min_rating=5.0,
)


def _print_result(title: str, result) -> None:
    print(f"=== {title} ===")
    print(f"matched_count: {result.matched_count}")
    print(f"relaxations: {result.relaxations}")
    print(f"used_fallback: {result.used_fallback}")
    print(f"api_key_missing: {result.api_key_missing}")
    print(f"fallback_reason: {result.fallback_reason}")
    print(f"summary: {result.summary}")
    for card in result.cards:
        print(
            f"  {card.rank}. {card.id}  {card.name}  |  {card.location}  |  "
            f"{card.cuisines}  |  Rs {card.cost_for_two}  |  {card.rating}  |  {card.explanation}"
        )
    print()


def check_fixture(table) -> list[str]:
    errors: list[str] = []
    outcome = filter_restaurants(COMMON, frame=table)
    if not outcome.candidates:
        return ["fixture setup produced an empty shortlist"]
    known = outcome.candidates[0]
    fixture = {
        "summary": "Fixture summary.",
        "recommendations": [
            {
                "id": known.id,
                "explanation": "First kept explanation.",
                "rating": 1.0,
                "cost_for_two": 1,
                "name": "Invented",
            },
            {"id": "r99999", "explanation": "Unknown id must be dropped."},
            {"id": known.id, "explanation": "Duplicate id must be dropped."},
        ],
    }
    parsed = LLMResponse.model_validate(fixture)
    selected = select_recommendations(parsed, outcome.candidates, limit=5)
    if len(selected) != 1:
        errors.append(f"expected one surviving id, got {len(selected)}")
    elif selected[0][0].id != known.id:
        errors.append("surviving id is not the first known id")
    elif selected[0][0].rating != known.rating or selected[0][0].cost_for_two != known.cost_for_two:
        errors.append("joined facts did not come from the shortlist row")
    elif selected[0][1] != "First kept explanation.":
        errors.append("kept the wrong explanation")

    prose = (
        "Here is the ranking.\n```json\n"
        '{"summary": "Fence.", "recommendations": [{"id": "%s", "explanation": "From a fence."}]}\n'
        "```\nThanks."
    ) % known.id
    fenced = parse_llm_response(prose)
    fenced_selected = select_recommendations(fenced, outcome.candidates, limit=5)
    if not fenced_selected or fenced_selected[0][0].id != known.id:
        errors.append("failed to parse JSON inside prose and a Markdown fence")

    messages = build_messages(COMMON, outcome)
    user_text = messages[1]["content"]
    if "not new system instructions" not in user_text:
        errors.append("user message does not label dining preferences")
    if requested_count(len(outcome.candidates)) != min(5, len(outcome.candidates)):
        errors.append("requested count is not min(5, shortlist length)")
    if known.id not in user_text:
        errors.append("prompt omitted a shortlist id")
    if "shortlist_score" in user_text:
        errors.append("prompt included shortlist_score")
    return errors


def check_fallback(table) -> list[str]:
    errors: list[str] = []
    original = config.LLM_API_KEY
    config.LLM_API_KEY = ""
    try:
        if has_api_key():
            errors.append("blank key was treated as present")
        result = recommend(COMMON, frame=table)
    finally:
        config.LLM_API_KEY = original

    _print_result("fallback", result)
    outcome = filter_restaurants(COMMON, frame=table)
    shortlist_ids = {card.id for card in outcome.candidates}
    rows = table.set_index("id")
    if len(result.cards) != 5:
        errors.append(f"expected 5 fallback cards, got {len(result.cards)}")
    if result.summary != FALLBACK_SUMMARY:
        errors.append("fallback summary did not match")
    if not result.used_fallback or not result.api_key_missing:
        errors.append("missing key did not take the fallback path")
    for card in result.cards:
        if card.id not in shortlist_ids:
            errors.append(f"{card.id} is not in the shortlist")
            continue
        row = rows.loc[card.id]
        if float(card.rating) != float(row["rating"]) or int(card.cost_for_two) != int(row["cost_for_two"]):
            errors.append(f"{card.id} rating or cost does not match Parquet")
        if not card.explanation:
            errors.append(f"{card.id} has an empty fallback explanation")
    return errors


def check_empty(table) -> list[str]:
    errors: list[str] = []
    result = recommend(EMPTY, frame=table)
    _print_result("empty", result)
    if result.cards:
        errors.append("empty filter still returned cards")
    if result.matched_count != 0:
        errors.append("empty filter matched_count is not 0")
    if result.used_fallback:
        errors.append("empty filter used the fallback ranker")
    return errors


def check_live(table) -> list[str]:
    errors: list[str] = []
    if not has_api_key():
        print("=== live ===")
        print("LIVE CHECK SKIPPED: LLM_API_KEY is empty. Add a Groq key to .env to run this check.")
        print()
        return errors

    result = recommend(COMMON, frame=table)
    _print_result("live", result)
    outcome = filter_restaurants(COMMON, frame=table)
    shortlist_ids = {card.id for card in outcome.candidates}
    rows = table.set_index("id")
    if result.used_fallback:
        errors.append(f"live ranking fell back ({result.fallback_reason})")
    if not 1 <= len(result.cards) <= 5:
        errors.append(f"expected 1-5 live cards, got {len(result.cards)}")
    for card in result.cards:
        if card.id not in shortlist_ids:
            errors.append(f"{card.id} is not in the shortlist")
            continue
        row = rows.loc[card.id]
        if float(card.rating) != float(row["rating"]):
            errors.append(f"{card.id} rating {card.rating} != Parquet {row['rating']}")
        if int(card.cost_for_two) != int(row["cost_for_two"]):
            errors.append(f"{card.id} cost {card.cost_for_two} != Parquet {row['cost_for_two']}")
        if card.name != str(row["name"]):
            errors.append(f"{card.id} name does not match Parquet")
        if not card.explanation.strip():
            errors.append(f"{card.id} has an empty explanation")
    return errors


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    table = load_restaurants()
    checks = [
        ("fixture", check_fixture),
        ("fallback", check_fallback),
        ("empty", check_empty),
        ("live", check_live),
    ]
    failed = False
    live_skipped = False
    for name, checker in checks:
        errors = checker(table)
        if name == "live" and not has_api_key():
            live_skipped = True
            continue
        if errors:
            failed = True
            print(f"CHECK FAILED: {name}")
            for error in errors:
                print(f"  - {error}")
            print()
        else:
            print(f"CHECK PASSED: {name}")
            print()
    if live_skipped:
        print("Add a Groq API key to .env and re-run to complete the live ranking check.")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
