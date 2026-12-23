# AI-Powered Restaurant Recommendation System

A Bangalore restaurant recommender built from the Zomato dataset. The cleaned restaurant table is produced by the preprocessor. Preference filtering and the 12-card shortlist run locally. Groq ranks that shortlist and writes the explanations.

The Vercel app is a FastAPI service plus a browser form. Local course demos can still use Streamlit.

Requires Python 3.12 or newer.

## Setup

From the project root:

```powershell
py -3 -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
pip install -r requirements-dev.txt
Copy-Item .env.example .env
```

Put your Groq API key in `.env` (`LLM_API_KEY`). Create a key at [console.groq.com](https://console.groq.com/keys). `.env` stays on this machine and is listed in `.gitignore`. The default Groq endpoint is `https://api.groq.com/openai/v1` and the default model is `openai/gpt-oss-20b`.

The working table is committed as `data/restaurants.parquet` and `data/vocabularies.json`. Rebuild it when you want a fresh copy (downloads the Hugging Face dataset into `data/raw/`):

```powershell
python -m src.preprocess
```

Budget bands use cost for two:

- low: up to ₹300
- medium: ₹301 to ₹600
- high: above ₹600

The form also filters by vote range: any, 0–50, 51–200, 201–500, 501–1,000, or 1,001 or more votes.

Preview filtering and the shortlist:

```powershell
python scripts/preview_shortlist.py
```

Preview Groq ranking, the id check, and the fallback path:

```powershell
python scripts/preview_recommend.py
```

Launch the local Streamlit app:

```powershell
streamlit run streamlit_app.py
```

Launch the FastAPI app used for Vercel:

```powershell
uvicorn api:app --reload
```

Open `http://127.0.0.1:8000`. The form reads locality and cuisine lists from `data/vocabularies.json`. Press **Recommend** to rank restaurants. Moving the minimum-rating slider does not download the dataset again.

## Vercel

Import [nikitabhagat-git/Zomato-Project](https://github.com/nikitabhagat-git/Zomato-Project) and set the FastAPI preset. Add these environment variables for Production and Preview:

- `LLM_BASE_URL` = `https://api.groq.com/openai/v1`
- `LLM_API_KEY` = your Groq key
- `LLM_MODEL` = `openai/gpt-oss-20b`

Keep the Groq key in Vercel project settings. After deploy, `GET /api/health` should return `{ "ok": true }`.
