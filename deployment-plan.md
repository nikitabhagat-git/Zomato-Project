# Deployment Plan: Vercel

This plan deploys the Bangalore restaurant recommender to [Vercel](https://vercel.com). The ranking pipeline in `src/` stays the source of truth. The public app on Vercel is a FastAPI service plus a browser form, because Vercel runs request/response Python apps.

The GitHub repository is [nikitabhagat-git/Zomato-Project](https://github.com/nikitabhagat-git/Zomato-Project). Local development can keep using Streamlit.

## Why the current app needs a Vercel shape

`streamlit run app.py` starts a long-lived Python server. The browser keeps a WebSocket session, and Streamlit stores form state in that process.

Vercel hosts [FastAPI and Flask](https://vercel.com/docs/frameworks/backend) as Vercel Functions. Each recommendation is one HTTP request. Instances scale down after idle time, and a function invocation ends at the plan duration limit (300 seconds on Hobby). A Streamlit session would drop when that instance stops.

Vercel also looks for a Python entrypoint named `app.py` and loads a top-level `app` object. The current Streamlit file is already named `app.py`, so a raw import of this repo into Vercel fails.

The recommendation flow already fits one request: collect preferences, including a vote-range dropdown, filter the table, ask Groq to rank 12 candidates, and return 5 cards. `src/filter.py`, `src/recommend.py`, `src/llm.py`, `src/prompt.py`, and `src/models.py` stay in place.

## Target architecture

```text
Browser form  --POST /api/recommend-->  FastAPI on Vercel
                                              |
                                              +--> data/restaurants.parquet
                                              +--> data/vocabularies.json
                                              +--> Groq chat API
```

| Piece | Choice | Role |
| --- | --- | --- |
| UI | Static HTML, CSS, and JavaScript in `public/` | Preference form, including the vote-range dropdown, and result cards. Visual language stays Bangalore Picks. |
| API | FastAPI in `api.py` | Loads vocabularies, runs `recommend()`, returns JSON. |
| Data | Committed Parquet and vocabulary JSON | About 0.7 MB. The 575 MB Hugging Face dump stays out of the bundle. |
| Secrets | Vercel environment variables | `LLM_API_KEY` lives on the server. The browser never receives it. |
| Local UI | Streamlit, renamed if needed | Course demos and the journeys in `implementation-plan.md`. |

Runtime packages for Vercel: `fastapi`, `pandas`, `pyarrow`, `pydantic`, `openai`, and `python-dotenv`. `streamlit` and `datasets` stay available for local work. Production requests read the committed table and skip Hugging Face.

## Phase map

| Phase | Outcome |
| --- | --- |
| 0. Runtime split | Streamlit keeps a local entry file. Vercel can load FastAPI from a supported entrypoint. |
| 1. Working table | `data/restaurants.parquet` and `data/vocabularies.json` are in git and small enough to bundle. |
| 2. FastAPI | `GET /api/vocabularies` and `POST /api/recommend` reuse the existing pipeline. |
| 3. Browser UI | The form, including the vote-range dropdown, cards, empty state, and missing-key banner work against the API. |
| 4. Vercel project | Python 3.12, env vars, bundle excludes, and a GitHub import. |
| 5. Verification | The recommendation journeys, including a vote-range journey, pass on the Vercel URL. |

## Phase 0 — Runtime split

**Goal.** Local Streamlit still runs. Vercel has a FastAPI file it can import.

**Create or change**

- Rename the Streamlit entry from `app.py` to `streamlit_app.py`. Update `README.md` so local launch is `streamlit run streamlit_app.py`.
- Add `api.py` later in Phase 2 as the Vercel entrypoint. Vercel detects `api.py` and the FastAPI `app` object.
- Pin Python with `.python-version` containing `3.12`. Vercel supports 3.12 through 3.15. The current README asks for 3.11 or newer; 3.12 satisfies both.
- Split dependencies:
  - `requirements.txt` lists production packages: `fastapi`, `pandas`, `pyarrow`, `pydantic`, `openai`, `python-dotenv`.
  - `requirements-dev.txt` adds `streamlit` and `datasets` for local preprocess and the Streamlit UI.

**Check**

- `streamlit run streamlit_app.py` still opens Bangalore Picks.
- `python -c "from src.recommend import recommend"` succeeds.

## Phase 1 — Working table

**Goal.** A Vercel instance can filter restaurants from files in the deployment bundle.

`data/restaurants.parquet` is about 709 KB. `data/vocabularies.json` is about 3 KB. Both belong in git for this deploy. `.gitignore` currently ignores the Parquet file, and `app.py` rebuilds it from Hugging Face when it is missing. A Vercel request should read the committed files. Downloading 575 MB during a function start is slow, needs the `datasets` package, and can exceed the function bundle.

**Create or change**

- Run `python -m src.preprocess` locally so the Parquet file and vocabulary file are current.
- Remove `data/restaurants.parquet` from `.gitignore`. Keep `.env`, `.venv/`, `__pycache__/`, and `data/raw/`.
- Commit both data files.
- Keep startup preprocess for local Streamlit. On Vercel, missing Parquet returns a clear API error.

**Check**

- `git ls-files data` lists `data/restaurants.parquet` and `data/vocabularies.json`.
- `data/raw/` stays untracked.
- The committed Parquet loads with `python -c "from src.filter import load_restaurants; print(len(load_restaurants()))"`.

## Phase 2 — FastAPI

**Goal.** One HTTP API runs the same recommendation pipeline the Streamlit app uses.

**Create**

- `api.py` with `app = FastAPI()`.
- `GET /api/vocabularies` returns `locations` and `cuisines` from `data/vocabularies.json`.
- `POST /api/recommend` accepts JSON:

```json
{
  "location": "Indiranagar",
  "budget": "medium",
  "cuisine": "North Indian",
  "min_rating": 3.5,
  "vote_range": "any",
  "additional_preferences": "family-friendly"
}
```

- The handler builds `Preference`, calls `recommend()`, and returns cards with rank, name, cuisine, rating, votes, cost for two, locality, and explanation, plus summary, match count, relaxation, and `api_key_missing`.
- `vote_range` accepts `any`, `0_50`, `51_200`, `201_500`, `501_1000`, or `1001_plus`. A missing or blank value is treated as `any`. An unknown value is rejected.
- Vote range is a hard filter on `votes`. Closed bands keep both ends. `1001_plus` keeps `votes >= 1001`. Relaxation can drop cuisine, widen budget, or drop location, and the vote range stays in force.
- Card facts still come from the cleaned table. The model supplies rank, explanation, and summary.
- Additional preferences stay capped at 500 characters through `Preference`.
- Load the Parquet table once per instance and reuse it.
- `GET /api/health` returns `{ "ok": true }` after the table loads.

`src/config.py` already reads `LLM_BASE_URL`, `LLM_API_KEY`, and `LLM_MODEL` from the environment. Vercel injects those variables. `load_dotenv` can stay for local `.env`.

The Groq timeout is 30 seconds. Set the recommend function `maxDuration` to 60 seconds so a slow model call can finish and still fall back.

**Check**

From the project root, with the virtual environment active:

```powershell
pip install -r requirements.txt
uvicorn api:app --reload
```

- `GET http://127.0.0.1:8000/api/vocabularies` returns non-empty locality and cuisine lists.
- `POST http://127.0.0.1:8000/api/recommend` with a tight preference returns up to 5 cards whose names exist in the table.
- The same POST with `"vote_range": "1001_plus"` returns cards whose `votes` are all at least 1,001.
- With `LLM_API_KEY` empty, the same POST returns fallback cards and `api_key_missing: true`.

## Phase 3 — Browser UI

**Goal.** A visitor can submit preferences and read cards on a normal web page.

**Create**

- `public/index.html`, `public/styles.css`, and `public/app.js`.
- Reuse the Bangalore Picks look from `streamlit_app.py` and `code.html`: dark background, saffron accents, preference form, and result cards.
- On load, fetch `/api/vocabularies` and fill the locality and cuisine lists. Include “Any locality in Bangalore” and “Any”.
- Fields match the current form: location, budget (low / medium / high), cuisine, minimum rating slider default 3.5, vote-range dropdown, additional preferences, and a Recommend button.
- The vote-range dropdown offers:
  - Any number of votes (default, value `any`)
  - 0–50 votes (`0_50`)
  - 51–200 votes (`51_200`)
  - 201–500 votes (`201_500`)
  - 501–1,000 votes (`501_1000`)
  - 1,001 or more votes (`1001_plus`)
- Submit calls `POST /api/recommend` with the selected `vote_range`. Render the status line, optional summary, up to 5 cards, the empty state, and the missing-key line.
- The empty state names the vote range that was tried and asks the visitor to choose a wider vote range when nothing matches.
- FastAPI serves `/` from `public/index.html` and static files from `public/`.

The Groq key stays on the server. Browser code calls only this app’s `/api` routes.

**Check**

- `uvicorn api:app --reload` opens the form at `http://127.0.0.1:8000`.
- The vote-range dropdown is present and defaults to “Any number of votes”.
- Submitting the form shows cards without a page reload.
- Choosing “1,001 or more votes” returns cards whose vote chips are all at least 1,001.
- Changing the rating slider does not download the dataset.
- View source and network responses contain no `LLM_API_KEY`.

## Phase 4 — Vercel project

**Goal.** GitHub `main` builds on Vercel and serves the FastAPI app.

**Create**

`vercel.json`:

```json
{
  "$schema": "https://openapi.vercel.sh/vercel.json",
  "functions": {
    "api.py": {
      "maxDuration": 60,
      "excludeFiles": "{.venv/**,data/raw/**,scripts/**,**/__pycache__/**,*.md,code.html,ProblemStatement.txt,streamlit_app.py}"
    }
  }
}
```

Keep `data/restaurants.parquet`, `data/vocabularies.json`, `src/`, `public/`, and `api.py` in the bundle. The Python function limit is 500 MB uncompressed. This project stays well under that once `.venv`, the raw dump, and docs are excluded.

**Vercel dashboard**

1. Import `nikitabhagat-git/Zomato-Project`.
2. Framework preset: FastAPI.
3. Root directory: repository root.
4. Environment variables for Production and Preview:

| Name | Value |
| --- | --- |
| `LLM_BASE_URL` | `https://api.groq.com/openai/v1` |
| `LLM_API_KEY` | Groq key from [console.groq.com/keys](https://console.groq.com/keys) |
| `LLM_MODEL` | `openai/gpt-oss-20b` |

5. Deploy. Copy the production URL.

`.env` stays on the local machine and stays in `.gitignore`. Put the key only in Vercel project settings.

**Check**

- The Vercel build log shows the FastAPI preset and Python 3.12.
- `https://<deployment>/api/health` returns `{ "ok": true }`.
- The production page loads locality and cuisine lists and shows the vote-range dropdown.

## Phase 5 — Verification

**Goal.** The live Vercel URL matches the journeys in `implementation-plan.md`, including the vote-range filter.

| Case | Setup | Expected |
| --- | --- | --- |
| Tight match | Real locality, medium budget, common cuisine, minimum rating 3.5, vote range any, extra preference such as “family-friendly”, valid API key in Vercel | Positive match count, no relaxation, up to 5 cards. Each explanation cites something on that card. Summary is visible. |
| Vote range | Indiranagar, medium budget, any cuisine, minimum rating 3.5, “1,001 or more votes” | Positive match count. Every card shows at least 1,001 votes. |
| Needs relaxation | A cuisine that matches nothing, other filters reasonable | Status records that cuisine was dropped. Cards still render. Vote range still applies after that relaxation. |
| Missing API key | Remove `LLM_API_KEY` from the Vercel project, redeploy, submit the tight match | Fallback summary is visible. Cards still show name, cuisine, rating, cost, and a factual explanation. Restore the key after this check. |

Also confirm:

- Additional preferences longer than 500 characters are truncated before the prompt is built.
- An unknown `vote_range` is rejected. A request that omits `vote_range` still ranks restaurants.
- Phone numbers and review text stay out of the UI.
- A cold start still returns recommendations from the committed Parquet file.
- Preview deployments use the same environment variables as production.

Record the production URL and the journey results in `README.md`.

## Local and production commands

Local preprocess and Streamlit:

```powershell
py -3 -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
pip install -r requirements-dev.txt
Copy-Item .env.example .env
python -m src.preprocess
streamlit run streamlit_app.py
```

Local FastAPI preview of the Vercel app:

```powershell
pip install -r requirements.txt
uvicorn api:app --reload
```

Deploy: push to `main`. Vercel builds from the connected GitHub repository.

## Bundle and runtime rules

- Ship the slim Parquet table. Leave `data/raw/` out of git and out of the Vercel bundle.
- Read restaurant facts from Parquet on each instance. Skip Hugging Face during a request.
- Keep Groq calls inside `src/llm.py` on the server.
- Set function duration long enough for the 30-second Groq timeout plus filtering.
- Treat instance memory as a cache. The next request can land on a new instance and reload Parquet.

## Definition of done

The Vercel deploy is complete when:

- The production URL opens the Bangalore Picks form with locality and cuisine lists filled and a vote-range dropdown.
- Recommend returns up to 5 restaurants from the cleaned table, limited to the chosen vote range, with explanations when Groq succeeds.
- A missing or failing model still shows the filtered fallback list.
- `LLM_API_KEY` is set in Vercel and absent from git, the browser, and API responses.
- The verification journeys, including the vote-range journey, pass on the production URL.
