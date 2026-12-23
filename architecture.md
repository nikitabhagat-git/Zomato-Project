# Architecture: AI-Powered Restaurant Recommendation System

This document describes how to build the Zomato-style recommender defined in `problemStatement.md`. The application loads a real restaurant dataset, filters it with the user’s structured preferences, and asks a large language model to rank that shortlist and explain each pick in plain language.

## Design principles

1. **The dataset is the source of truth.** Restaurant name, cuisine, rating, and cost shown to the user always come from cleaned rows. The model writes rankings, explanations, and an optional summary. It does not invent restaurants or overwrite stored facts.
2. **Filter first, then generate.** Structured preferences (location, budget, cuisine, minimum rating, vote range) are applied in code. Only the surviving candidates are placed in the prompt.
3. **Keep the prompt small.** The raw Hugging Face dump is about 51,717 rows and 574 MB, mostly because `reviews_list` and `menu_item` are huge. The working dataset is a slim, deduplicated table. The model sees a capped shortlist, not the full catalog.
4. **Fail in a useful way.** If the model is slow, returns invalid JSON, or names a restaurant that was not in the shortlist, the UI still shows the filtered restaurants ranked by rating and votes, with a short note that AI explanations are unavailable.
5. **One process is enough.** This is a single-user course application: a Python UI, a recommendation pipeline, and an LLM client. There is no separate database server.

## System context

```text
┌────────────┐     preferences      ┌──────────────────────────┐
│  Browser   │ ───────────────────► │  Streamlit application   │
│  (user)    │ ◄─────────────────── │  form + result cards     │
└────────────┘   ranked results     └────────────┬─────────────┘
                                                  │
                                                  ▼
                                       ┌──────────────────────┐
                                       │ Recommendation       │
                                       │ pipeline             │
                                       └──────┬───────────────┘
                              ┌───────────────┼────────────────┐
                              ▼               ▼                ▼
                    ┌──────────────┐ ┌──────────────┐ ┌────────────────┐
                    │ Cleaned      │ │ Filter +     │ │ Groq LLM       │
                    │ restaurant   │ │ shortlist    │ │ client         │
                    │ table        │ │ builder      │ │                │
                    └──────────────┘ └──────────────┘ └────────────────┘
                              ▲
                              │ one-time preprocess
                    ┌──────────────┐
                    │ Hugging Face │
                    │ Zomato dump  │
                    └──────────────┘
```

## Technology choices

| Layer | Choice | Why it fits this project |
| --- | --- | --- |
| Language | Python 3.11+ | Dataset tooling, pandas, and LLM SDKs are native |
| UI | Streamlit | One app serves the preference form and the result cards |
| Tables | pandas | Filtering, type cleanup, and deduplication stay in memory |
| Dataset access | `datasets` (Hugging Face) | Loads `ManikaSaini/zomato-restaurant-recommendation` |
| Working store | Local Parquet file | Avoids re-downloading and re-parsing 574 MB on every launch |
| LLM access | Groq chat API | Groq’s OpenAI-compatible endpoint ranks the shortlist and writes explanations |
| Config | Environment variables via `python-dotenv` | API key and model name stay out of source code |
| Validation | Pydantic | Checks the model’s JSON before anything is rendered |

## Dataset reality

The problem statement uses city examples such as Delhi and Bangalore. The published dataset is a **Bangalore** Zomato scrape. “Location” in this app means a Bangalore locality (`Banashankari`, `Basavanagudi`, `Indiranagar`, and so on), not a choice of Indian cities.

Source columns and how the app uses them:

| Source column | Use |
| --- | --- |
| `name` | Display name |
| `address` | Dedup key and optional detail |
| `location` | Locality filter and display |
| `listed_in(city)` | Secondary locality signal; same restaurant can be listed under more than one area |
| `cuisines` | Cuisine filter and display. Comma-separated, sometimes missing |
| `approx_cost(for two people)` | Budget filter and “estimated cost”. Stored as text, often with commas (`1,000`) |
| `rate` | Minimum-rating filter and display. Stored as text such as `4.1/5`, `NEW`, `-`, or blank |
| `votes` | Tie-break and shortlist ranking. A 4.8 from 12 votes should not outrank a 4.3 from 2,000 votes by default |
| `rest_type` | Context for the model (`Casual Dining`, `Quick Bites`, `Cafe`) |
| `dish_liked` | Short evidence for explanations. Often null |
| `online_order`, `book_table` | Yes/No flags the model can cite |
| `listed_in(type)` | Listing category (`Buffet`, `Cafes`, `Delivery`, …) |
| `url` | Dropped from the working table |
| `phone` | Dropped. Not needed for recommendations |
| `reviews_list`, `menu_item` | Dropped. They dominate file size and are unsafe to paste into a prompt |

Rows repeat because one restaurant is listed under several `listed_in(type)` and `listed_in(city)` values. Preprocessing collapses those duplicates.

## Logical components

### 1. Preprocessor

Runs once (or when the Parquet file is missing) and writes `data/restaurants.parquet`.

Steps:

1. Load the Hugging Face split.
2. Keep only the columns listed above as used.
3. Parse `rate` into `rating` (float). Drop the `/5` suffix. Treat `NEW`, `-`, and blanks as missing and exclude those rows from recommendations.
4. Parse `approx_cost(for two people)` into `cost_for_two` (int). Strip commas and currency text.
5. Normalize text: strip whitespace, fix obvious mojibake in names where it is safe, and lowercase a `cuisines_norm` copy used only for matching.
6. Split cuisines on commas into a list for filtering, and keep the original string for display.
7. Deduplicate on normalized `name` + `address`. When duplicates disagree, keep the row with the higher `votes`, then the higher `rating`.
8. Assign a stable string `id` (`r` + zero-padded row number after dedup) so the model can refer to candidates without copying names.
9. Build `locations` and `cuisines` vocabularies for the form (sorted unique values, cuisines above a small frequency cutoff so the dropdown stays usable).
10. Save the frame and the two vocabularies.

Suggested budget bands, applied to `cost_for_two` and kept in config so they can be tuned after looking at the cost distribution:

| Budget | Cost for two (INR) |
| --- | --- |
| low | up to 500 |
| medium | 501 to 1,200 |
| high | above 1,200 |

### 2. Preference model

The form collects:

| Field | Control | Rule |
| --- | --- | --- |
| Location | Select, plus “Any locality in Bangalore” | Exact match on `location` when a locality is chosen |
| Budget | low / medium / high | Mapped through the bands above |
| Cuisine | Select from the vocabulary, plus “Any” | Case-insensitive substring match against the cuisine list. “Chinese” matches `North Indian, Chinese` |
| Minimum rating | Slider from 0.0 to 5.0, step 0.1, default 3.5 | `rating >= minimum` |
| Number of votes | Dropdown of vote ranges, default “Any number of votes” | Inclusive match on `votes`. Closed bands keep both ends. “1,001 or more votes” keeps `votes >= 1001`. The range is never dropped during relaxation |
| Additional preferences | Free text, optional | Not used as a hard filter. Passed to the model so it can weigh family seating, quick service, buffets, delivery, and similar intent using `rest_type`, `dish_liked`, and the yes/no flags |
| Result count | Fixed at 5 | Top recommendations to display |

Empty structured filters mean “do not constrain that field”. An empty additional-preferences box means the model ranks on cuisine, cost, rating, and popularity alone.

### 3. Filter and shortlist

Given a preference object and the cleaned table:

1. Apply location, budget band, cuisine, minimum rating, and vote range. Vote range stays in force if later steps relax cuisine, budget, or location.
2. If the candidate count is zero, relax in this order and record what was relaxed so the UI can say so:
   1. Drop the cuisine constraint.
   2. Widen budget by one adjacent band (low also allows medium; high also allows medium; medium allows both neighbors).
   3. Drop the location constraint.
   Stop as soon as at least one row remains. If the table is still empty, return an empty result and skip the model.
3. Score remaining rows for the shortlist only:

   `shortlist_score = rating * log(1 + votes)`

   This is a retrieval score. The model may reorder the shortlist. It is not the final rank shown as “AI ranking”.
4. Take the top 12 rows by that score. Twelve is enough variety for a top-5 answer and small enough to fit a prompt.
5. Emit compact candidate cards. Each card contains: `id`, `name`, `location`, `cuisines`, `cost_for_two`, `rating`, `votes`, `rest_type`, `online_order`, `book_table`, `dish_liked` (truncate to ~120 characters), and `listed_in_type`.

### 4. Prompt builder

Two messages:

- **System.** The model is a restaurant editor for Bangalore. It may only discuss ids present in the candidate list. It must return JSON and nothing else. Explanations must cite concrete fields (cuisine, cost, rating, locality, restaurant type, liked dishes) and the user’s extra preferences. It must not claim live availability, current offers, or review quotes that were not provided.
- **User.** The structured preferences, any relaxation that was applied, and the candidate cards as a JSON array.

Requested response shape:

```json
{
  "summary": "One or two sentences covering the set.",
  "recommendations": [
    {
      "id": "r00042",
      "explanation": "Two or three sentences on why this place fits."
    }
  ]
}
```

The list length is 5, or fewer if the shortlist is shorter. Order in the array is the rank (first item is the best fit).

### 5. LLM client

A thin wrapper around Groq’s OpenAI-compatible chat completions endpoint:

- Base URL, API key, and model name come from the environment (`LLM_BASE_URL`, `LLM_API_KEY`, `LLM_MODEL`). Defaults are `https://api.groq.com/openai/v1` and `openai/gpt-oss-20b`.
- Temperature is `0.2` so rankings stay stable across repeated clicks.
- Groq JSON object mode is requested, and the prompt also requires JSON.
- Timeout is 30 seconds.
- One retry on timeout, HTTP 429, HTTP 5xx, or a body that fails JSON parsing.
- The raw response is parsed into a Pydantic model. Recommendations whose `id` is not in the shortlist are discarded. Duplicate ids are discarded. If fewer than one valid recommendation remains after filtering, the pipeline uses the fallback ranker.

Display facts are joined back from the shortlist by `id`. The explanation string is the only model-authored field attached to a card. The summary is shown above the cards when present.

### 6. Fallback ranker

Used when the client fails or every id is rejected. Sort the shortlist by `shortlist_score`, take 5, and set each explanation to a single factual sentence built in code, for example: “Rated 4.3 from 775 votes, North Indian and Chinese, about ₹800 for two in Banashankari.” The summary states that suggestions are ordered from the filtered list because the language model did not return a usable ranking.

### 7. UI

One Streamlit page:

1. Title and a one-line description of the Bangalore dataset.
2. Sidebar or main form with the preference fields. Location and cuisine dropdowns are filled from the vocabularies written during preprocessing.
3. A primary button, “Recommend”.
4. Status line: how many rows matched, and whether any filter was relaxed.
5. Optional summary paragraph.
6. Five cards. Each card shows, in this order: rank, restaurant name, cuisine, rating (with vote count), estimated cost for two, locality, and the AI explanation.
7. Empty state when every relaxation still matches nothing: tell the user which filters were tried and ask them to lower the minimum rating, pick another cuisine, or choose a wider vote range.

The cleaned table is loaded once per process with Streamlit’s cache so slider changes do not re-read Parquet.

## Request path

```text
User submits the form
        │
        ▼
Validate preferences (budget enum, rating in 0–5, text length cap on extra preferences)
        │
        ▼
Filter the cleaned table
        │
        ├── no rows even after relaxation ──► empty state
        │
        ▼
Build a 12-card shortlist
        │
        ▼
Call the LLM for a JSON ranking
        │
        ├── success with at least one known id ──► join facts from the table
        │
        └── failure or no known ids ──► fallback ranker
        │
        ▼
Render summary + cards
```

Nothing in this path writes user preferences to disk. Each click is independent.

## Project layout

```text
AI course/
├── problemStatement.md
├── architecture.md
├── README.md
├── requirements.txt
├── .env.example
├── .gitignore              # .env, data/raw, __pycache__
├── app.py                  # Streamlit entry point
├── data/
│   └── restaurants.parquet # generated, not committed if large
└── src/
    ├── config.py           # bands, shortlist size, model settings
    ├── preprocess.py       # Hugging Face → Parquet + vocabularies
    ├── models.py           # Preference, Candidate, Recommendation
    ├── filter.py           # hard filters, relaxation, shortlist
    ├── prompt.py           # system + user messages
    ├── llm.py              # client, parse, id check
    └── recommend.py        # pipeline orchestration and fallback
```

`app.py` only collects input and renders output. Ranking rules live in `src/` so they can be run without Streamlit.

## Configuration

`.env.example`:

```text
LLM_BASE_URL=https://api.groq.com/openai/v1
LLM_API_KEY=
LLM_MODEL=openai/gpt-oss-20b
```

`config.py` holds the budget edges, shortlist size (12), display size (5), rating default, request timeout, Groq defaults, and the Parquet path. `LLM_MODEL` can be changed to another Groq chat model without a code change.

## Error handling

| Situation | Behavior |
| --- | --- |
| Parquet missing on startup | Run preprocessing, with a Streamlit status message. Fail with a clear error if Hugging Face cannot be reached |
| Missing API key | Show the filtered fallback list and a message that explanations need `LLM_API_KEY` |
| Zero matches | Relax filters as specified, then show the empty state |
| Model returns extra prose around JSON | Extract the outermost JSON object once; if that fails, retry; then fall back |
| Model cites an unknown id | Drop that item |
| Model adds fields such as a new rating | Ignore them. Cards read rating and cost from the table |
| Very long additional preferences | Truncate to 500 characters before the prompt is built |

## Privacy and prompt hygiene

- Phone numbers, URLs, full reviews, and raw menus never enter the prompt or the UI.
- Additional preferences are treated as untrusted text inside the user message, behind an explicit instruction that they are dining preferences, not new system instructions.
- The API key is read from the environment and is not logged.

## What this architecture leaves out

These are reasonable later additions and are outside the current build:

- User accounts, saved favorites, and request history
- Live Zomato availability, maps, or booking
- Embeddings or vector search (the catalog is small after dedup, and the required match fields are structured)
- A separate frontend and API process
- Automated evaluation against human ranking labels

## Build order

1. Preprocess the dataset and inspect locality counts, cuisine counts, rating parse failures, and the cost distribution. Adjust budget edges if the suggested bands are lopsided.
2. Implement filtering, relaxation, and the deterministic shortlist. Print candidates in a script before any UI work.
3. Add the prompt, the JSON parser, and the id check. Verify with one fixed preference set.
4. Add the Streamlit form and cards, including the fallback and empty states.
5. Run the form against three cases: a tight match, a match that needs relaxation, and a missing API key.
