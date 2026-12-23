# Implementation Plan: AI-Powered Restaurant Recommendation System

This plan turns `problemStatement.md` and `architecture.md` into sequential build phases. Each phase has a single outcome, the files it creates, and a check that must pass before the next phase starts.

The product is a Streamlit app for Bangalore restaurants from the Hugging Face dataset `ManikaSaini/zomato-restaurant-recommendation`. Structured preferences filter the table, including a vote-range dropdown. Groq ranks a shortlist of 12 and explains the top 5. Name, cuisine, rating, votes, and cost on every card come from the cleaned table.

## Phase map

| Phase | Outcome | Problem-statement step |
| --- | --- | --- |
| 0. Scaffold | Runnable Python project with config and ignore rules | — |
| 1. Data ingestion | Slim Parquet table and form vocabularies | Load and preprocess the dataset |
| 2. Filtering | Preference object, hard filters, relaxation, 12-card shortlist | User input and the integration layer |
| 3. Recommendation engine | Prompt, LLM client, id check, fallback pipeline | LLM rank, explanation, and summary |
| 4. Output display | Streamlit form and result cards | User-friendly results |
| 5. Verification | Three scripted user journeys pass | End-to-end workflow |

Work that `architecture.md` lists as out of scope stays out of every phase: accounts, favorites, live availability, maps, embeddings, a separate API, and labeled ranking evaluation.

## Phase 0 — Project scaffold

**Goal.** A Python 3.11+ project that imports cleanly, reads settings from the environment, and does not commit secrets or the raw dump.

**Create**

- `requirements.txt` with `pandas`, `pyarrow`, `datasets`, `pydantic`, `openai`, `python-dotenv`, and `streamlit`
- `.env.example` with `LLM_BASE_URL`, `LLM_API_KEY`, and `LLM_MODEL`
- `.gitignore` covering `.env`, `__pycache__/`, `.venv/`, `data/raw/`, and `data/restaurants.parquet`
- `src/config.py` with budget edges (low ≤ 500, medium 501–1,200, high > 1,200), vote-range bands (`any`, `0_50`, `51_200`, `201_500`, `501_1000`, `1001_plus`), shortlist size 12, display size 5, default minimum rating 3.5, default vote range `any`, extra-preference cap 500 characters, LLM timeout 30 seconds, temperature 0.2, and paths for the Parquet file and vocabulary JSON
- `src/__init__.py`
- `README.md` with setup: create a virtual environment, install requirements, copy `.env.example` to `.env`, and the command to launch later (`streamlit run app.py`)

**Check**

- `python -c "from src import config"` succeeds.
- `.env` is absent from git status after a local copy is made.

## Phase 1 — Data ingestion

**Goal.** One local table that later phases can filter without downloading 574 MB again.

**Create**

- `src/preprocess.py`
- `data/restaurants.parquet` (generated)
- `data/vocabularies.json` (generated): sorted localities, and cuisines that appear often enough to keep the dropdown usable

**Tasks**

1. Load `ManikaSaini/zomato-restaurant-recommendation` with the Hugging Face `datasets` library.
2. Keep `name`, `address`, `location`, `listed_in(city)`, `cuisines`, `approx_cost(for two people)`, `rate`, `votes`, `rest_type`, `dish_liked`, `online_order`, `book_table`, and `listed_in(type)`.
3. Leave `url`, `phone`, `reviews_list`, and `menu_item` out of the frame.
4. Parse `rate` into float `rating` by stripping `/5`. Drop rows whose rate is `NEW`, `-`, blank, or otherwise unparsable.
5. Parse `approx_cost(for two people)` into int `cost_for_two` after removing commas. Drop rows with no cost.
6. Strip whitespace on text fields. Repair obvious mojibake in `name` only when the replacement is unambiguous. Build `cuisines_norm` (lowercase) for matching, and keep the original `cuisines` string for display.
7. Deduplicate on normalized `name` + `address`. On conflict, keep the higher `votes`, then the higher `rating`.
8. Assign `id` as `r` plus a zero-padded row number after dedup, so ids stay stable for a given Parquet file.
9. Write a small inspection printout: row count before and after dedup, count of dropped ratings, count of dropped costs, number of localities, top cuisines, and the cost distribution (min, quartiles, max, and counts inside each budget band).
10. If a budget band holds almost none of the rows or almost all of them, update the edges in `src/config.py` and record the final edges in `README.md`.

**Check**

- Parquet reloads in a fresh process and includes `id`, `rating`, and `cost_for_two`.
- A sample of five rows shows numeric rating and cost, a locality, and no phone or review text.
- Running preprocess a second time overwrites the same paths and does not append duplicate files.

## Phase 2 — Preferences, filter, and shortlist

**Goal.** Given a preference object, return either a shortlist of at most 12 candidate cards or a structured empty result. No network calls.

**Create**

- `src/models.py` with Pydantic models:
  - `Preference`: location (locality or any), budget (`low` | `medium` | `high`), cuisine (value or any), `min_rating` in 0–5, `vote_range` (`any` | `0_50` | `51_200` | `201_500` | `501_1000` | `1001_plus`), `additional_preferences` truncated to 500 characters
  - `Candidate`: the card fields below
  - `FilterOutcome`: matched row count, relaxations applied, candidates
- `src/filter.py`
- `scripts/preview_shortlist.py` that builds one hard-coded preference, prints the outcome, and exits

**Filter behavior**

1. Location, when set, is an exact match on `location`.
2. Budget uses the edges in `config.py`.
3. Cuisine is a case-insensitive match against the cuisine list. `Chinese` matches `North Indian, Chinese`.
4. `rating >= min_rating`.
5. Vote range, when set, is an inclusive match on `votes`. `any` does not constrain votes. Closed bands keep both ends. `1001_plus` keeps `votes >= 1001`. Vote range is a hard filter and is never dropped during relaxation.
6. Additional preferences do not remove rows.
7. When the filtered set is empty, relax in order and stop at the first non-empty set. Vote range and minimum rating stay in force on every step:
   1. Drop cuisine.
   2. Widen budget by one adjacent band (low also allows medium; high also allows medium; medium allows both neighbors).
   3. Drop location.
8. When every step is still empty, return an empty outcome and the list of relaxations that were attempted.
9. Otherwise score with `rating * log(1 + votes)`, sort descending, and take 12.
10. Each card includes `id`, `name`, `location`, `cuisines`, `cost_for_two`, `rating`, `votes`, `rest_type`, `online_order`, `book_table`, `dish_liked` truncated to about 120 characters, and `listed_in_type`.

**Check**

Run `preview_shortlist.py` for the match, vote-range, relaxation, and empty cases and confirm:

- A common case (a real locality, medium budget, a common cuisine, minimum rating 3.5, vote range any) returns 1–12 cards, all inside the budget band and at or above the rating floor.
- Indiranagar, medium budget, any cuisine, minimum rating 3.5, and vote range `1001_plus` returns a non-empty shortlist whose cards all have at least 1,001 votes and no relaxation.
- An impossible cuisine returns a non-empty shortlist only after the outcome records that cuisine was dropped. Vote range still applies after that relaxation.
- A minimum rating of 5.0 combined with a rare locality can return empty, and the outcome names every relaxation that was tried. A tight vote range on that same preference stays empty too.

## Phase 3 — Recommendation engine

**Goal.** A single function, `recommend(preference) -> result`, that asks Groq to rank the shortlist, joins model output back to table facts, and falls back cleanly when Groq cannot be used.

**Create**

- `src/prompt.py` with a system message and a user message
- `src/llm.py` — Groq chat client over the OpenAI-compatible API
- `src/recommend.py`
- `scripts/preview_recommend.py` for the fixture, fallback, and live checks
- Extend `src/models.py` with the LLM response shape and the display result

**Prompt**

- System: Bangalore restaurant editor; discuss only ids in the candidate list; return JSON only; explanations cite cuisine, cost, rating, locality, restaurant type, liked dishes, and the user’s extra preferences; do not claim live availability, offers, or review quotes.
- User: structured preferences (including vote range), relaxations applied, and the candidate array.
- Response shape: `summary` plus `recommendations` of `{id, explanation}`. List order is rank. Ask for 5 items, or fewer when the shortlist is shorter.
- Place additional preferences in the user message as dining text, with an instruction that they are not new system instructions.

**Client**

- Provider is Groq. Call `https://api.groq.com/openai/v1/chat/completions` with the OpenAI Python SDK (`base_url` set to Groq).
- Default model is `openai/gpt-oss-20b`. `LLM_MODEL` can select another Groq chat model, such as `openai/gpt-oss-120b`.
- Read `LLM_BASE_URL`, `LLM_API_KEY`, and `LLM_MODEL` from the environment. A blank base URL or model uses the Groq defaults. A blank key is treated as missing and is never sent as a bearer token.
- Temperature 0.2, timeout 30 seconds, Groq JSON object mode (`response_format: {type: json_object}`). The prompt itself also requires JSON.
- For GPT-OSS models, request low reasoning effort and omit the reasoning field so the message body is the JSON ranking.
- Retry once on timeout, HTTP 429, HTTP 5xx, or a body that is not parseable JSON.
- If Groq rejects JSON object mode, retry once without forcing that format.
- If the body has prose around JSON, extract the outermost object once.
- Parse with Pydantic. Drop unknown ids and duplicate ids.
- Join surviving ids to shortlist rows. The explanation is the only model-authored field on a card. Ignore any rating or cost the model adds.
- Do not log `LLM_API_KEY` or raw review-sized source fields. Log the failure category only.

**Fallback**

Use the fallback when the Groq API key is missing, the call fails after the retry, or no valid id remains. Sort the shortlist by `shortlist_score`, take 5, and set each explanation to one factual sentence (rating, votes, cuisines, cost for two, locality). The summary states that the list is the filtered order because the language model did not return a usable ranking.

Skip the client entirely when Phase 2 returned no rows.

**Check**

Run `python scripts/preview_recommend.py` and confirm:

- With a valid Groq key and the common preference from Phase 2, the result has up to 5 cards, every id exists in the shortlist, and displayed rating and cost match the Parquet row.
- With `LLM_API_KEY` unset, the same preference returns 5 fallback cards and the fallback summary.
- A fixture response that mixes one known id, one unknown id, and a duplicate keeps only the first known id.

## Phase 4 — Output display

**Goal.** A one-page Streamlit app. `app.py` collects input and renders output. Ranking stays in `src/recommend.py`.

**Create**

- `app.py`

**Screen**

1. Title and one line stating that recommendations use the Bangalore Zomato dataset.
2. Form fields:
   - Location select, including “Any locality in Bangalore”, options from `vocabularies.json`
   - Budget: low, medium, high
   - Cuisine select, including “Any”, options from `vocabularies.json`
   - Minimum rating slider, 0.0–5.0, step 0.1, default 3.5
   - Vote-range dropdown:
     - Any number of votes (default)
     - 0–50 votes
     - 51–200 votes
     - 201–500 votes
     - 501–1,000 votes
     - 1,001 or more votes
   - Additional preferences text area
3. Button labeled “Recommend”.
4. On startup, if Parquet is missing, run preprocessing and show a status message. If Hugging Face cannot be reached, show that error and stop.
5. Load the table with Streamlit cache so slider moves do not re-read Parquet.
6. After a successful recommendation:
   - Status line with matched row count and any relaxation
   - Summary paragraph when present
   - Up to 5 cards, in rank order, each showing rank, name, cuisine, rating with vote count, estimated cost for two, locality, and explanation
7. Empty state: name the filters that were tried, including the vote range, and ask the user to lower the minimum rating, pick another cuisine, or choose a wider vote range.
8. Missing API key still renders fallback cards, plus a line that explanations need `LLM_API_KEY`.

**Check**

- `streamlit run app.py` opens the form with locality and cuisine lists populated from the vocabulary file.
- Submitting the form calls `recommend` once per click.
- Changing the slider does not trigger a new Hugging Face download.

## Phase 5 — Verification

**Goal.** The three journeys from `architecture.md` behave as specified in the browser.

| Case | Setup | Expected |
| --- | --- | --- |
| Tight match | Real locality, medium budget, common cuisine, minimum rating 3.5, vote range any, a short extra preference such as “family-friendly”, valid API key | Status shows a positive match count and no relaxation. Up to 5 cards. Each explanation mentions something present on that card (cuisine, cost, rating, locality, or type). Summary is visible. |
| Vote range | Indiranagar, medium budget, any cuisine, minimum rating 3.5, “1,001 or more votes” | Status shows a positive match count. Every card shows at least 1,001 votes. |
| Needs relaxation | A cuisine string that matches nothing, other filters reasonable | Status records that cuisine was dropped. Cards still render. |
| Missing API key | Same as the tight match, key removed from the environment, app restarted | Fallback summary is visible. Cards still show name, cuisine, rating, cost, and a factual explanation. |

Also confirm:

- Additional preferences longer than 500 characters are truncated before the prompt is built.
- Phone numbers and review text never appear in the UI.
- A second click with the same form does not write a preferences file.

Record the three results in `README.md` as the manual test list. Fix any failure in the phase that owns it, then re-run that case.

## Suggested sequence of work sessions

| Session | Phases | Stop when |
| --- | --- | --- |
| 1 | 0 and 1 | Parquet and the cost-band printout look right |
| 2 | 2 | The preview script covers the match, relaxation, and empty cases |
| 3 | 3 | One live ranking and one fallback ranking both join to table facts |
| 4 | 4 and 5 | The three browser journeys pass |

## Definition of done

The implementation is complete when:

- The app loads the cleaned Zomato table and accepts location, budget, cuisine, minimum rating, vote range, and additional preferences.
- Recommendations are limited to restaurants that survived filtering or the documented relaxation, including the chosen vote range.
- Each card shows restaurant name, cuisine, rating, estimated cost, and an explanation.
- A summary appears when the model returns one.
- A missing or failing model still shows a useful filtered list.
- Secrets stay in `.env`, and reviews, menus, and phone numbers stay out of the prompt and the UI.
