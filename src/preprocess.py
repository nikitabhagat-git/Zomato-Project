"""Load the Zomato dataset, clean it, and write the working table.

Run from the project root:

    python -m src.preprocess
"""

from __future__ import annotations

import json
import re
from collections import Counter

import pandas as pd

from src.config import (
    BUDGET_HIGH_MIN,
    BUDGET_LOW_MAX,
    BUDGET_MEDIUM_MAX,
    BUDGET_MEDIUM_MIN,
    CUISINE_MIN_FREQUENCY,
    DATA_DIR,
    DATASET_ID,
    PARQUET_PATH,
    RAW_CACHE_DIR,
    VOCABULARY_PATH,
)

KEEP_COLUMNS = [
    "name",
    "address",
    "location",
    "listed_in(city)",
    "cuisines",
    "approx_cost(for two people)",
    "rate",
    "votes",
    "rest_type",
    "dish_liked",
    "online_order",
    "book_table",
    "listed_in(type)",
]

TEXT_COLUMNS = [
    "name",
    "address",
    "location",
    "listed_in_city",
    "cuisines",
    "rest_type",
    "dish_liked",
    "online_order",
    "book_table",
    "listed_in_type",
]

OUTPUT_COLUMNS = [
    "id",
    "name",
    "address",
    "location",
    "listed_in_city",
    "cuisines",
    "cuisines_norm",
    "cost_for_two",
    "rating",
    "votes",
    "rest_type",
    "dish_liked",
    "online_order",
    "book_table",
    "listed_in_type",
]

_RATE_PATTERN = re.compile(r"^(\d+(?:\.\d+)?)\s*/\s*5$")
_COST_CLEAN = re.compile(r"[₹,\s]|rs\.?|inr", re.IGNORECASE)
_MOJIBAKE_MARKERS = ("Ã", "Â", "â€")


def _decode_cp1252_controls(text: str) -> str:
    """Map leftover Windows-1252 bytes that survived mojibake repair, such as \\x92."""
    chars: list[str] = []
    changed = False
    for char in text:
        code = ord(char)
        if 0x80 <= code <= 0x9F:
            try:
                chars.append(bytes([code]).decode("cp1252"))
            except UnicodeDecodeError:
                chars.append(char)
                continue
            changed = True
        else:
            chars.append(char)
    return "".join(chars) if changed else text


def parse_rating(value: object) -> float | None:
    """Return a 0–5 rating, or None when the source value cannot be used."""
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return None
    text = str(value).strip()
    if not text or text.upper() == "NEW" or text == "-":
        return None
    match = _RATE_PATTERN.match(text)
    if not match:
        return None
    rating = float(match.group(1))
    if rating < 0 or rating > 5:
        return None
    return rating


def parse_cost(value: object) -> int | None:
    """Return cost for two as an int, or None when the source value is unusable."""
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return None
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        number = float(value)
        if pd.isna(number) or number < 0:
            return None
        return int(round(number))
    text = _COST_CLEAN.sub("", str(value).strip())
    if not text:
        return None
    try:
        number = float(text)
    except ValueError:
        return None
    if number < 0:
        return None
    return int(round(number))


def _mojibake_score(text: str) -> int:
    return sum(text.count(marker) for marker in _MOJIBAKE_MARKERS)


def repair_name(value: str) -> str:
    """Repair unambiguous mojibake in a restaurant name. Leave ambiguous text unchanged."""
    current = value
    for _ in range(12):
        if _mojibake_score(current) == 0:
            break
        try:
            candidate = current.encode("latin-1").decode("utf-8")
        except (UnicodeEncodeError, UnicodeDecodeError):
            break
        if candidate == current or _mojibake_score(candidate) >= _mojibake_score(current):
            break
        current = candidate
    # A successful peel can leave a Windows-1252 byte, such as \x92 for an apostrophe.
    return _decode_cp1252_controls(current)


def split_cuisines(value: str) -> tuple[str, list[str]]:
    if not value:
        return "", []
    tokens = [part.strip() for part in value.split(",") if part.strip()]
    display = ", ".join(tokens)
    normalized = [token.casefold() for token in tokens]
    return display, normalized


def _text(value: object) -> str:
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return ""
    return str(value).strip()


def load_source() -> pd.DataFrame:
    """Download the Hugging Face split and keep only the columns the app uses."""
    try:
        from datasets import load_dataset

        dataset = load_dataset(
            DATASET_ID,
            split="train",
            cache_dir=str(RAW_CACHE_DIR),
        )
    except Exception as exc:  # noqa: BLE001 — surface any fetch failure clearly
        raise RuntimeError(
            f"Could not load dataset {DATASET_ID} from Hugging Face: {exc}"
        ) from exc

    drop = [column for column in dataset.column_names if column not in KEEP_COLUMNS]
    if drop:
        dataset = dataset.remove_columns(drop)
    missing = [column for column in KEEP_COLUMNS if column not in dataset.column_names]
    if missing:
        raise RuntimeError(f"Dataset is missing required columns: {missing}")
    return dataset.to_pandas()


def clean_frame(source: pd.DataFrame) -> tuple[pd.DataFrame, dict[str, int]]:
    frame = source.rename(
        columns={
            "listed_in(city)": "listed_in_city",
            "listed_in(type)": "listed_in_type",
        }
    ).copy()

    stats = {
        "rows_loaded": int(len(frame)),
        "dropped_blank_name": 0,
        "dropped_rating": 0,
        "dropped_cost": 0,
        "rows_before_dedup": 0,
        "rows_merged": 0,
        "rows_after_dedup": 0,
    }

    for column in TEXT_COLUMNS:
        if column == "cuisines":
            continue
        frame[column] = frame[column].map(_text)

    frame["name"] = frame["name"].map(repair_name)
    blank_name = frame["name"] == ""
    stats["dropped_blank_name"] = int(blank_name.sum())
    frame = frame.loc[~blank_name].copy()

    frame["rating"] = frame["rate"].map(parse_rating)
    dropped_rating = frame["rating"].isna()
    stats["dropped_rating"] = int(dropped_rating.sum())
    frame = frame.loc[~dropped_rating].copy()

    frame["cost_for_two"] = frame["approx_cost(for two people)"].map(parse_cost)
    dropped_cost = frame["cost_for_two"].isna()
    stats["dropped_cost"] = int(dropped_cost.sum())
    frame = frame.loc[~dropped_cost].copy()
    frame["cost_for_two"] = frame["cost_for_two"].astype(int)

    frame["votes"] = pd.to_numeric(frame["votes"], errors="coerce").fillna(0).astype(int)
    frame.loc[frame["votes"] < 0, "votes"] = 0

    displays: list[str] = []
    norms: list[list[str]] = []
    for raw in frame["cuisines"]:
        display, normalized = split_cuisines(_text(raw))
        displays.append(display)
        norms.append(normalized)
    frame["cuisines"] = displays
    frame["cuisines_norm"] = norms

    frame["_name_key"] = frame["name"].str.casefold()
    frame["_address_key"] = frame["address"].str.casefold()
    stats["rows_before_dedup"] = int(len(frame))

    frame = frame.sort_values(
        by=["_name_key", "_address_key", "votes", "rating", "location", "listed_in_city"],
        ascending=[True, True, False, False, True, True],
        kind="mergesort",
    )
    frame = frame.drop_duplicates(subset=["_name_key", "_address_key"], keep="first")
    stats["rows_after_dedup"] = int(len(frame))
    stats["rows_merged"] = stats["rows_before_dedup"] - stats["rows_after_dedup"]

    frame = frame.sort_values(
        by=["_name_key", "_address_key"],
        ascending=[True, True],
        kind="mergesort",
    ).reset_index(drop=True)

    width = max(5, len(str(len(frame))))
    frame["id"] = [f"r{index:0{width}d}" for index in range(1, len(frame) + 1)]
    frame = frame.drop(columns=["_name_key", "_address_key", "rate", "approx_cost(for two people)"])
    return frame[OUTPUT_COLUMNS], stats


def build_vocabularies(frame: pd.DataFrame) -> dict[str, list[str]]:
    locations = sorted({value for value in frame["location"] if value})
    counts: Counter[str] = Counter()
    labels: dict[str, str] = {}
    for tokens, display in zip(frame["cuisines_norm"], frame["cuisines"], strict=True):
        display_tokens = [part.strip() for part in display.split(",") if part.strip()]
        for token, label in zip(tokens, display_tokens, strict=True):
            counts[token] += 1
            labels.setdefault(token, label)
    cuisines = sorted(
        (labels[token] for token, count in counts.items() if count >= CUISINE_MIN_FREQUENCY),
        key=str.casefold,
    )
    return {"locations": locations, "cuisines": cuisines}


def budget_counts(frame: pd.DataFrame) -> dict[str, int]:
    cost = frame["cost_for_two"]
    return {
        "low": int((cost <= BUDGET_LOW_MAX).sum()),
        "medium": int(((cost >= BUDGET_MEDIUM_MIN) & (cost <= BUDGET_MEDIUM_MAX)).sum()),
        "high": int((cost >= BUDGET_HIGH_MIN).sum()),
    }


def print_inspection(frame: pd.DataFrame, stats: dict[str, int], vocabularies: dict[str, list[str]]) -> None:
    cost = frame["cost_for_two"]
    cuisine_counts: Counter[str] = Counter()
    for tokens in frame["cuisines_norm"]:
        cuisine_counts.update(tokens)
    top_cuisines = cuisine_counts.most_common(10)
    bands = budget_counts(frame)
    total = max(len(frame), 1)

    print("Inspection")
    print(f"  rows loaded: {stats['rows_loaded']}")
    print(f"  dropped blank name: {stats['dropped_blank_name']}")
    print(f"  dropped rating: {stats['dropped_rating']}")
    print(f"  dropped cost: {stats['dropped_cost']}")
    print(f"  rows before dedup: {stats['rows_before_dedup']}")
    print(f"  rows merged as duplicates: {stats['rows_merged']}")
    print(f"  rows after dedup: {stats['rows_after_dedup']}")
    print(f"  localities: {len(vocabularies['locations'])}")
    print(f"  dropdown cuisines (>= {CUISINE_MIN_FREQUENCY} rows): {len(vocabularies['cuisines'])}")
    print("  top cuisines:")
    for name, count in top_cuisines:
        print(f"    {name}: {count}")
    print(
        "  cost for two:"
        f" min={int(cost.min())}"
        f" q1={float(cost.quantile(0.25)):.0f}"
        f" median={float(cost.median()):.0f}"
        f" q3={float(cost.quantile(0.75)):.0f}"
        f" max={int(cost.max())}"
    )
    print("  budget bands:")
    for name, count in bands.items():
        print(f"    {name}: {count} ({count / total:.1%})")


def write_outputs(frame: pd.DataFrame, vocabularies: dict[str, list[str]]) -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    parquet_tmp = PARQUET_PATH.with_suffix(".parquet.tmp")
    vocab_tmp = VOCABULARY_PATH.with_suffix(".json.tmp")
    frame.to_parquet(parquet_tmp, index=False)
    vocab_tmp.write_text(json.dumps(vocabularies, indent=2, ensure_ascii=False), encoding="utf-8")
    parquet_tmp.replace(PARQUET_PATH)
    vocab_tmp.replace(VOCABULARY_PATH)


def preprocess() -> pd.DataFrame:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    RAW_CACHE_DIR.mkdir(parents=True, exist_ok=True)
    source = load_source()
    frame, stats = clean_frame(source)
    if frame.empty:
        raise RuntimeError("Preprocessing produced no restaurant rows.")
    vocabularies = build_vocabularies(frame)
    write_outputs(frame, vocabularies)
    print_inspection(frame, stats, vocabularies)
    print(f"Wrote {PARQUET_PATH}")
    print(f"Wrote {VOCABULARY_PATH}")
    return frame


def main() -> None:
    try:
        preprocess()
    except RuntimeError as exc:
        raise SystemExit(str(exc)) from exc


if __name__ == "__main__":
    main()
