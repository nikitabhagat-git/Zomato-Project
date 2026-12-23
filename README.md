# AI-Powered Restaurant Recommendation System

A Streamlit app that recommends Bangalore restaurants from the Zomato dataset. The cleaned restaurant table is produced by the preprocessor. Preference filtering and the 12-card shortlist run locally. Groq ranks that shortlist and writes the explanations.

Requires Python 3.11 or newer.

## Setup

From the project root:

```powershell
py -3 -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env
```

Put your Groq API key in `.env` (`LLM_API_KEY`). Create a key at [console.groq.com](https://console.groq.com/keys). `.env` stays on this machine and is listed in `.gitignore`. The default Groq endpoint is `https://api.groq.com/openai/v1` and the default model is `openai/gpt-oss-20b`.

Build the working table once (downloads the Hugging Face dataset into `data/raw/`):

```powershell
python -m src.preprocess
```

That writes `data/restaurants.parquet` and `data/vocabularies.json`. Budget bands use cost for two:

- low: up to ₹300
- medium: ₹301 to ₹600
- high: above ₹600

Preview filtering and the shortlist:

```powershell
python scripts/preview_shortlist.py
```

Preview Groq ranking, the id check, and the fallback path:

```powershell
python scripts/preview_recommend.py
```

Launch the app:

```powershell
streamlit run app.py
```

The form reads locality and cuisine lists from `data/vocabularies.json`. Press **Recommend** to rank restaurants. Moving the minimum-rating slider does not download the dataset again.
