"""Streamlit UI for Bangalore restaurant recommendations.

The form collects preferences and renders cards. Ranking stays in src.recommend.
"""

from __future__ import annotations

import html
import json
import sys
from pathlib import Path

import pandas as pd
import streamlit as st

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.config import (
    BUDGET_LOW_MAX,
    BUDGET_MEDIUM_MAX,
    BUDGET_MEDIUM_MIN,
    DEFAULT_MIN_RATING,
    EXTRA_PREFERENCE_CAP,
    PARQUET_PATH,
    VOCABULARY_PATH,
    VOTE_RANGE_CHOICES,
    VOTE_RANGE_KEY_BY_LABEL,
    VOTE_RANGE_LABEL_BY_KEY,
)
from src.filter import load_restaurants
from src.models import Preference, RecommendationCard, RecommendationResult
from src.preprocess import build_vocabularies, preprocess, write_outputs
from src.recommend import recommend

ANY_LOCATION = "Any locality in Bangalore"
ANY_CUISINE = "Any"
ANY_VOTES = VOTE_RANGE_LABEL_BY_KEY["any"]
BUDGET_OPTIONS = ("Low", "Medium", "High")
VOTE_RANGE_OPTIONS = [label for _, label in VOTE_RANGE_CHOICES]
RELAXATION_LABELS = {
    "cuisine": "cuisine",
    "budget": "budget",
    "location": "location",
}

# Visual language adapted from 21st.dev: Light Amber Aurora, Liquid Glass CTA,
# Spotlight Card, and Shimmer Button. Streamlit cannot host those React pieces,
# so the same look is rebuilt in CSS for this page.
THEME_CSS = """
<style>
@import url("https://fonts.googleapis.com/css2?family=Fraunces:opsz,wght@9..144,560;9..144,650&family=Inter:wght@400;500;600;700&display=swap");

:root {
  --ink-night: #09080A;
  --charcoal-panel: rgba(18, 16, 20, 0.72);
  --soft-graphite: rgba(28, 24, 22, 0.78);
  --muted-line: rgba(255, 232, 204, 0.12);
  --warm-saffron: #F0A15A;
  --on-warm-saffron: #1A1008;
  --saffron-hover: #FFB77A;
  --amber-glow: #F5B944;
  --mint-leaf: #8FDBB0;
  --off-white: #F6F1E8;
  --cool-gray: #B7B0A4;
  --amber-alert: #E8B86D;
  --amber-container: rgba(48, 28, 8, 0.72);
  --soft-rose: #E7A0A0;
  --rose-container: rgba(54, 13, 16, 0.72);
}

html, body, .stApp {
  background: var(--ink-night) !important;
  color: var(--off-white);
  font-family: Inter, sans-serif;
}

[data-testid="stAppViewContainer"] {
  background: transparent !important;
}

.stApp {
  position: relative;
  overflow-x: hidden;
}

.stApp::before {
  content: "";
  position: fixed;
  inset: 0;
  pointer-events: none;
  z-index: 0;
  background:
    radial-gradient(ellipse 70% 50% at 8% -8%, rgba(245, 185, 68, 0.28), transparent 55%),
    radial-gradient(ellipse 55% 42% at 92% 4%, rgba(184, 110, 0, 0.22), transparent 52%),
    radial-gradient(ellipse 48% 38% at 78% 92%, rgba(240, 161, 90, 0.14), transparent 58%),
    radial-gradient(ellipse 40% 30% at 18% 88%, rgba(143, 219, 176, 0.08), transparent 55%),
    #09080A;
  animation: bp-aurora 18s ease-in-out infinite alternate;
}

.stApp::after {
  content: "";
  position: fixed;
  inset: 0;
  pointer-events: none;
  z-index: 0;
  opacity: 0.18;
  background-image: url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='140' height='140'%3E%3Cfilter id='n'%3E%3CfeTurbulence type='fractalNoise' baseFrequency='.85' numOctaves='2' stitchTiles='stitch'/%3E%3C/filter%3E%3Crect width='100%25' height='100%25' filter='url(%23n)' opacity='.55'/%3E%3C/svg%3E");
}

@keyframes bp-aurora {
  0% { filter: hue-rotate(0deg) saturate(1); transform: scale(1); }
  100% { filter: hue-rotate(12deg) saturate(1.12); transform: scale(1.04); }
}

@media (prefers-reduced-motion: reduce) {
  .stApp::before { animation: none; }
  .bp-card, div[data-testid="stFormSubmitButton"] button { transition: none !important; }
}

[data-testid="stAppViewContainer"],
[data-testid="stHeader"] {
  position: relative;
  z-index: 1;
  background: transparent !important;
}

[data-testid="stToolbar"] {
  right: 12px;
}

[data-testid="stDecoration"] {
  display: none;
}

.block-container {
  max-width: 74rem !important;
  padding: 28px 24px 56px !important;
  position: relative;
  z-index: 1;
}

#MainMenu, footer, [data-testid="stStatusWidget"] {
  visibility: hidden;
}

h1, h2, h3, p, label, span, div {
  font-family: Inter, sans-serif;
}

[data-testid="stMarkdownContainer"] h1,
[data-testid="stMarkdownContainer"] h2,
[data-testid="stMarkdownContainer"] h3 {
  padding: 0 !important;
  margin: 0 !important;
}

.bp-header {
  display: flex;
  flex-direction: column;
  gap: 8px;
  padding: 8px 0 22px;
  margin-bottom: 8px;
}

.bp-eyebrow {
  margin: 0;
  font-size: 12px;
  line-height: 16px;
  letter-spacing: 0.16em;
  font-weight: 600;
  text-transform: uppercase;
  color: var(--warm-saffron);
}

h1.bp-title,
.bp-title {
  margin: 0 !important;
  padding: 0 !important;
  font-family: Fraunces, "Times New Roman", serif !important;
  font-size: clamp(34px, 5vw, 52px) !important;
  line-height: 1.05 !important;
  letter-spacing: -0.03em !important;
  font-weight: 650 !important;
  background: linear-gradient(180deg, #FFF6E8 0%, #F0A15A 72%, #C47832 100%) !important;
  -webkit-background-clip: text !important;
  background-clip: text !important;
  color: transparent !important;
}

.bp-subtitle {
  margin: 0;
  max-width: 38rem;
  font-size: 15px;
  line-height: 22px;
  color: var(--cool-gray);
}

.bp-form-head {
  display: flex;
  flex-direction: column;
  gap: 4px;
  margin-bottom: 4px;
}

.bp-form-head h2,
.bp-idle h2 {
  margin: 0 !important;
  padding: 0 !important;
  font-family: Fraunces, "Times New Roman", serif !important;
  font-size: 24px !important;
  line-height: 30px !important;
  letter-spacing: -0.02em !important;
  font-weight: 560 !important;
  color: var(--off-white) !important;
}

.bp-budget-help {
  margin: -4px 0 8px;
  font-size: 12px;
  line-height: 16px;
  letter-spacing: 0.02em;
  font-weight: 500;
  color: var(--cool-gray);
}

.bp-glass {
  background: var(--charcoal-panel);
  border: 1px solid var(--muted-line);
  border-radius: 20px;
  box-shadow:
    0 24px 60px rgba(0, 0, 0, 0.35),
    inset 0 1px 0 rgba(255, 244, 226, 0.08);
  backdrop-filter: blur(22px);
  -webkit-backdrop-filter: blur(22px);
}

.bp-summary {
  background: var(--soft-graphite);
  border: 1px solid var(--muted-line);
  border-radius: 20px;
  padding: 18px 20px;
  display: flex;
  flex-direction: column;
  gap: 8px;
  margin-bottom: 16px;
  box-shadow: inset 0 1px 0 rgba(255, 244, 226, 0.06);
  backdrop-filter: blur(18px);
}

.bp-summary p {
  margin: 0;
}

.bp-status {
  font-size: 16px;
  line-height: 22px;
  font-weight: 600;
  color: var(--off-white);
}

.bp-summary-copy {
  font-size: 15px;
  line-height: 22px;
  color: var(--cool-gray);
}

.bp-banner {
  border-radius: 14px;
  padding: 12px 16px;
  display: flex;
  align-items: flex-start;
  gap: 12px;
  margin-bottom: 16px;
  backdrop-filter: blur(12px);
}

.bp-banner-warning {
  background: var(--amber-container);
  border: 1px solid rgba(232, 184, 109, 0.45);
  color: var(--amber-alert);
}

.bp-banner-empty, .bp-banner-error {
  background: var(--rose-container);
  border: 1px solid rgba(231, 160, 160, 0.4);
  color: var(--soft-rose);
}

.bp-banner p {
  margin: 0;
  font-size: 14px;
  line-height: 20px;
}

.bp-idle {
  background: var(--charcoal-panel);
  border: 1px solid var(--muted-line);
  border-radius: 20px;
  padding: 28px 24px;
  color: var(--cool-gray);
  display: flex;
  flex-direction: column;
  gap: 10px;
  min-height: 220px;
  justify-content: center;
  box-shadow:
    0 24px 60px rgba(0, 0, 0, 0.28),
    inset 0 1px 0 rgba(255, 244, 226, 0.08);
  backdrop-filter: blur(22px);
}

.bp-idle p {
  margin: 0;
  font-size: 15px;
  line-height: 22px;
}

.bp-card {
  position: relative;
  overflow: hidden;
  background: var(--charcoal-panel);
  border: 1px solid var(--muted-line);
  border-radius: 20px;
  padding: 18px 18px 16px;
  display: flex;
  flex-direction: column;
  gap: 12px;
  margin-bottom: 14px;
  box-shadow:
    0 18px 40px rgba(0, 0, 0, 0.28),
    inset 0 1px 0 rgba(255, 244, 226, 0.07);
  backdrop-filter: blur(20px);
  -webkit-backdrop-filter: blur(20px);
  transition: transform 180ms ease, border-color 180ms ease, box-shadow 180ms ease;
}

.bp-card::before {
  content: "";
  position: absolute;
  inset: -40% auto auto -20%;
  width: 220px;
  height: 220px;
  background: radial-gradient(circle, rgba(240, 161, 90, 0.22), transparent 68%);
  opacity: 0;
  transition: opacity 180ms ease;
  pointer-events: none;
}

.bp-card:hover {
  transform: translateY(-3px);
  border-color: rgba(240, 161, 90, 0.42);
  box-shadow:
    0 24px 50px rgba(240, 161, 90, 0.12),
    inset 0 1px 0 rgba(255, 244, 226, 0.1);
}

.bp-card:hover::before {
  opacity: 1;
}

.bp-card-head {
  display: flex;
  align-items: flex-start;
  gap: 12px;
  position: relative;
}

.bp-rank {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 32px;
  height: 32px;
  border-radius: 9999px;
  background: linear-gradient(180deg, #FFD08A 0%, #F0A15A 100%);
  color: var(--on-warm-saffron);
  font-size: 13px;
  line-height: 16px;
  font-weight: 700;
  flex-shrink: 0;
  box-shadow: 0 0 18px rgba(240, 161, 90, 0.35);
}

.bp-card h2 {
  margin: 0 !important;
  padding: 0 !important;
  font-family: Fraunces, "Times New Roman", serif !important;
  font-size: 22px !important;
  line-height: 28px !important;
  letter-spacing: -0.02em !important;
  font-weight: 560 !important;
  color: var(--off-white) !important;
}

.bp-cuisine {
  margin: 4px 0 0;
  font-size: 14px;
  line-height: 20px;
  color: var(--cool-gray);
}

.bp-meta {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
  position: relative;
}

.bp-chip {
  display: inline-flex;
  align-items: center;
  border-radius: 9999px;
  background: rgba(255, 244, 226, 0.05);
  border: 1px solid rgba(255, 232, 204, 0.12);
  padding: 5px 10px;
  font-size: 12px;
  line-height: 16px;
  letter-spacing: 0.01em;
  font-weight: 500;
  color: var(--off-white);
  font-variant-numeric: tabular-nums;
}

.bp-chip-rating {
  color: var(--mint-leaf);
  border-color: rgba(143, 219, 176, 0.28);
  background: rgba(143, 219, 176, 0.08);
  font-weight: 600;
}

.bp-explain {
  margin: 0;
  font-size: 15px;
  line-height: 23px;
  color: #D4CDC2;
  position: relative;
}

div[data-testid="stForm"] {
  background: var(--charcoal-panel);
  border: 1px solid var(--muted-line) !important;
  border-radius: 20px;
  padding: 18px 16px 16px;
  box-shadow:
    0 24px 60px rgba(0, 0, 0, 0.32),
    inset 0 1px 0 rgba(255, 244, 226, 0.08);
  backdrop-filter: blur(22px);
  -webkit-backdrop-filter: blur(22px);
}

div[data-testid="stForm"] label,
div[data-testid="stWidgetLabel"] p,
div[data-testid="stWidgetLabel"] label {
  font-size: 12px !important;
  line-height: 16px !important;
  letter-spacing: 0.08em !important;
  font-weight: 600 !important;
  text-transform: uppercase;
  color: var(--cool-gray) !important;
}

div[data-baseweb="select"] > div,
div[data-baseweb="textarea"] textarea,
.stTextArea textarea {
  background: rgba(12, 10, 12, 0.55) !important;
  border-color: var(--muted-line) !important;
  color: var(--off-white) !important;
  border-radius: 12px !important;
}

div[data-baseweb="select"] span,
div[data-baseweb="select"] svg {
  color: var(--off-white) !important;
  fill: var(--off-white) !important;
}

.stTextArea textarea::placeholder {
  color: var(--cool-gray) !important;
}

div[data-baseweb="popover"] ul,
div[data-baseweb="menu"] {
  background: #161218 !important;
  color: var(--off-white) !important;
  border: 1px solid var(--muted-line) !important;
}

.stSlider [data-baseweb="slider"] div[role="slider"] {
  background: var(--warm-saffron) !important;
  box-shadow: 0 0 0 6px rgba(240, 161, 90, 0.16);
}

.stSlider [data-testid="stSliderTickBar"],
.stSlider [data-testid="stSliderTickBar"] p {
  color: var(--cool-gray) !important;
  font-variant-numeric: tabular-nums;
}

.stSlider [data-testid="stSliderThumbValue"],
.stSlider [data-testid="stSliderThumbValue"] p {
  color: var(--warm-saffron) !important;
  font-weight: 600;
  font-variant-numeric: tabular-nums;
}

div[data-testid="stElementContainer"]:has([data-testid="stButtonGroup"]),
[data-testid="stButtonGroup"] {
  width: 100% !important;
  max-width: 100% !important;
}

[data-testid="stButtonGroup"] [role="radiogroup"] {
  width: 100% !important;
  display: grid !important;
  grid-template-columns: repeat(3, minmax(0, 1fr)) !important;
  gap: 4px !important;
  background: rgba(12, 10, 12, 0.55) !important;
  border: 1px solid var(--muted-line) !important;
  border-radius: 12px !important;
  padding: 4px !important;
}

button[data-variant="segmented_control"] {
  width: 100% !important;
  min-width: 0 !important;
  border: none !important;
  background: transparent !important;
  color: var(--cool-gray) !important;
  border-radius: 8px !important;
  box-shadow: none !important;
  overflow: visible !important;
}

button[data-variant="segmented_control"] p {
  overflow: visible !important;
  text-overflow: unset !important;
  white-space: nowrap !important;
}

button[data-variant="segmented_control"][aria-checked="true"],
button[data-variant="segmented_control"][data-selected="true"] {
  background: linear-gradient(180deg, #FFD08A 0%, #F0A15A 100%) !important;
  color: var(--on-warm-saffron) !important;
  font-weight: 600 !important;
}

button[data-variant="segmented_control"][aria-checked="true"] *,
button[data-variant="segmented_control"][data-selected="true"] * {
  color: var(--on-warm-saffron) !important;
}

[data-testid="stHeaderActionElements"] {
  display: none !important;
}

div[data-testid="stFormSubmitButton"] button {
  position: relative;
  overflow: hidden;
  width: 100%;
  background: linear-gradient(180deg, #FFD08A 0%, #F0A15A 100%) !important;
  color: var(--on-warm-saffron) !important;
  border: none !important;
  border-radius: 9999px !important;
  font-size: 16px !important;
  font-weight: 700 !important;
  padding: 12px 16px !important;
  box-shadow: 0 10px 28px rgba(240, 161, 90, 0.28);
}

div[data-testid="stFormSubmitButton"] button::after {
  content: "";
  position: absolute;
  inset: 0;
  background: linear-gradient(110deg, transparent 20%, rgba(255, 255, 255, 0.45) 48%, transparent 72%);
  transform: translateX(-120%);
  animation: bp-shimmer 2.8s ease-in-out infinite;
}

@keyframes bp-shimmer {
  0%, 55% { transform: translateX(-120%); }
  80%, 100% { transform: translateX(120%); }
}

@media (prefers-reduced-motion: reduce) {
  div[data-testid="stFormSubmitButton"] button::after { animation: none; }
}

div[data-testid="stFormSubmitButton"] button:hover {
  background: linear-gradient(180deg, #FFE0A8 0%, #FFB77A 100%) !important;
  color: var(--on-warm-saffron) !important;
}

div[data-testid="stFormSubmitButton"] button p {
  color: var(--on-warm-saffron) !important;
  font-weight: 700 !important;
}

[data-testid="stAlert"] {
  background: var(--charcoal-panel);
  color: var(--off-white);
  border-radius: 14px;
}

[data-testid="stSpinner"] {
  color: var(--warm-saffron) !important;
}

@media (min-width: 901px) {
  div[data-testid="stHorizontalBlock"] > div:first-child {
    position: sticky;
    top: 16px;
    align-self: flex-start;
  }
}

@media (max-width: 900px) {
  div[data-testid="stHorizontalBlock"] {
    flex-direction: column !important;
  }

  div[data-testid="stHorizontalBlock"] > div {
    width: 100% !important;
    flex: 1 1 auto !important;
  }
}
</style>
"""


@st.cache_data(show_spinner=False)
def cached_restaurants() -> pd.DataFrame:
    """Read Parquet once per process. Slider moves reuse this table."""
    return load_restaurants()


def _load_vocabularies(frame: pd.DataFrame) -> dict[str, list[str]]:
    if VOCABULARY_PATH.exists():
        try:
            payload = json.loads(VOCABULARY_PATH.read_text(encoding="utf-8"))
            locations = [str(item) for item in payload.get("locations", []) if str(item).strip()]
            cuisines = [str(item) for item in payload.get("cuisines", []) if str(item).strip()]
            if locations and cuisines:
                return {"locations": locations, "cuisines": cuisines}
        except (OSError, json.JSONDecodeError, TypeError, AttributeError):
            pass

    vocabularies = build_vocabularies(frame)
    write_outputs(frame, vocabularies)
    return vocabularies


def ensure_working_data() -> tuple[pd.DataFrame, dict[str, list[str]]]:
    """Load the cleaned table, preprocessing first when Parquet is missing."""
    if not PARQUET_PATH.exists():
        with st.status("Restaurant table is missing. Downloading and cleaning the Bangalore dataset…"):
            try:
                preprocess()
            except Exception as exc:  # noqa: BLE001 — show the fetch failure and stop
                st.error(f"Could not prepare the restaurant table: {exc}")
                st.stop()
        st.success("Restaurant table is ready.")

    try:
        frame = cached_restaurants()
        vocabularies = _load_vocabularies(frame)
    except Exception as exc:  # noqa: BLE001 — missing files or unreadable data
        st.error(f"Could not load the restaurant table: {exc}")
        st.stop()

    if not vocabularies["locations"] or not vocabularies["cuisines"]:
        st.error("Locality and cuisine lists are empty. Rebuild the table with python -m src.preprocess.")
        st.stop()
    return frame, vocabularies


def _plain(text: object) -> str:
    return html.escape("" if text is None else str(text), quote=True)


def _inr(amount: int) -> str:
    return f"₹{amount:,}"


def _budget_help() -> str:
    return (
        f"Low ≤ {_inr(BUDGET_LOW_MAX)}, "
        f"Medium {_inr(BUDGET_MEDIUM_MIN)}–{_inr(BUDGET_MEDIUM_MAX)}, "
        f"High above {_inr(BUDGET_MEDIUM_MAX)} for two"
    )


def _relaxation_phrase(relaxations: list[str]) -> str:
    labels = [RELAXATION_LABELS.get(item, item) for item in relaxations]
    if not labels:
        return ""
    if len(labels) == 1:
        return labels[0]
    if len(labels) == 2:
        return f"{labels[0]} and {labels[1]}"
    return f"{', '.join(labels[:-1])}, and {labels[-1]}"


def status_line(result: RecommendationResult) -> str:
    count = result.matched_count
    noun = "restaurant" if count == 1 else "restaurants"
    if result.relaxations:
        return (
            f"Matched {count} {noun}. "
            f"Relaxed {_relaxation_phrase(result.relaxations)}."
        )
    return f"Matched {count} {noun}."


def empty_state_message(preference: Preference, result: RecommendationResult) -> str:
    location = preference.location if preference.constrains_location else ANY_LOCATION
    cuisine = preference.cuisine if preference.constrains_cuisine else ANY_CUISINE
    tried = [
        f"location {location}",
        f"budget {preference.budget}",
        f"cuisine {cuisine}",
        f"minimum rating {preference.min_rating:.1f}",
        f"vote range {VOTE_RANGE_LABEL_BY_KEY.get(preference.vote_range, preference.vote_range)}",
    ]
    if result.relaxations:
        tried.append(f"relaxations {_relaxation_phrase(result.relaxations)}")
    return (
        "No restaurants matched after trying "
        + "; ".join(tried)
        + ". Lower the minimum rating, pick another cuisine, or choose a wider vote range."
    )


def render_header() -> None:
    st.markdown(
        """
        <div class="bp-header">
          <p class="bp-eyebrow">Bangalore dining</p>
          <h1 class="bp-title">Bangalore Picks</h1>
          <p class="bp-subtitle">Recommendations from the Bangalore Zomato dataset</p>
        </div>
        """,
        unsafe_allow_html=True,
    )


def render_banner(message: str, kind: str) -> None:
    st.markdown(
        (
            f"<div class='bp-banner bp-banner-{kind}' role='status'>"
            f"<p>{_plain(message)}</p>"
            "</div>"
        ),
        unsafe_allow_html=True,
    )


def render_card(card: RecommendationCard) -> None:
    cuisine = card.cuisines or "Cuisine not listed"
    locality = card.location or "Locality not listed"
    votes = f"{int(card.votes):,}"
    st.markdown(
        (
            "<article class='bp-card'>"
            "<div class='bp-card-head'>"
            f"<span class='bp-rank'>{int(card.rank)}</span>"
            "<div>"
            f"<h2>{_plain(card.name)}</h2>"
            f"<p class='bp-cuisine'>{_plain(cuisine)}</p>"
            "</div></div>"
            "<div class='bp-meta'>"
            f"<span class='bp-chip bp-chip-rating'>{card.rating:.1f} · {votes} votes</span>"
            f"<span class='bp-chip'>Estimated cost for two: {_inr(int(card.cost_for_two))}</span>"
            f"<span class='bp-chip'>{_plain(locality)}</span>"
            "</div>"
            f"<p class='bp-explain'>{_plain(card.explanation)}</p>"
            "</article>"
        ),
        unsafe_allow_html=True,
    )


def render_result(preference: Preference, result: RecommendationResult) -> None:
    if not result.cards:
        render_banner(empty_state_message(preference, result), "empty")
        return

    summary_html = f"<p class='bp-status'>{_plain(status_line(result))}</p>"
    if result.summary.strip():
        summary_html += f"<p class='bp-summary-copy'>{_plain(result.summary.strip())}</p>"
    st.markdown(f"<div class='bp-summary'>{summary_html}</div>", unsafe_allow_html=True)

    if result.api_key_missing:
        render_banner("Explanations need LLM_API_KEY.", "warning")

    for card in result.cards:
        render_card(card)


def main() -> None:
    st.set_page_config(page_title="Bangalore Picks", layout="wide")
    st.markdown(THEME_CSS, unsafe_allow_html=True)
    render_header()

    frame, vocabularies = ensure_working_data()
    location_options = [ANY_LOCATION, *vocabularies["locations"]]
    cuisine_options = [ANY_CUISINE, *vocabularies["cuisines"]]

    left, right = st.columns([1, 1.85], gap="large")

    with left:
        with st.form("preferences", border=False):
            st.markdown(
                """
                <div class="bp-form-head">
                  <p class="bp-eyebrow">Preferences</p>
                  <h2>Find a table</h2>
                </div>
                """,
                unsafe_allow_html=True,
            )
            location = st.selectbox("Location", location_options, index=0)
            budget_choice = st.segmented_control(
                "Budget",
                options=BUDGET_OPTIONS,
                default="Medium",
            )
            st.markdown(f"<p class='bp-budget-help'>{_budget_help()}</p>", unsafe_allow_html=True)
            cuisine = st.selectbox("Cuisine", cuisine_options, index=0)
            min_rating = st.slider(
                "Minimum rating",
                min_value=0.0,
                max_value=5.0,
                value=float(DEFAULT_MIN_RATING),
                step=0.1,
                format="%.1f",
            )
            vote_label = st.selectbox("Number of votes", VOTE_RANGE_OPTIONS, index=0)
            additional = st.text_area(
                "Additional preferences",
                value="",
                max_chars=EXTRA_PREFERENCE_CAP,
                placeholder="Optional notes such as family-friendly or quick service",
                height=96,
            )
            submitted = st.form_submit_button("Recommend", use_container_width=True)

    budget = (budget_choice or "Medium").casefold()

    if submitted:
        preference = Preference(
            location=location,
            budget=budget,
            cuisine=cuisine,
            min_rating=min_rating,
            vote_range=VOTE_RANGE_KEY_BY_LABEL.get(vote_label, "any"),
            additional_preferences=additional,
        )
        with right:
            with st.spinner("Finding restaurants…"):
                result = recommend(preference, frame=frame)
        st.session_state["last_preference"] = preference
        st.session_state["last_result"] = result

    stored_result = st.session_state.get("last_result")
    stored_preference = st.session_state.get("last_preference")
    with right:
        if stored_result is not None and stored_preference is not None:
            render_result(stored_preference, stored_result)
        elif not submitted:
            st.markdown(
                """
                <div class="bp-idle">
                  <p class="bp-eyebrow">Ready when you are</p>
                  <h2>Five restaurants, ranked for your table</h2>
                  <p>Set location, budget, cuisine, rating, and votes, then press Recommend.</p>
                </div>
                """,
                unsafe_allow_html=True,
            )


main()
