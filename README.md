# Currency Converter (FastAPI + Docker)

A small web app that converts currencies using **free** services only:

- **Exchange rates:** Frankfurter (https://frankfurter.dev), no API key needed
- **AI question box:** Groq `openai/gpt-oss-120b` (free key from https://console.groq.com/keys)

Features: a normal converter, an "Ask in plain English" box (LLM tool calling, same idea as the notebook),
a rate-history chart, and caching so the exchange-rate API is not called again and again.

## Project layout

```
currency-converter/
  app/
    main.py        web server and API routes (FastAPI)
    rates.py       talks to Frankfurter: latest rate, history, caching
    cache.py       tiny in-memory cache (TTL cache)
    assistant.py   the AI part: tools + Groq LLM (same flow as the notebook)
  static/
    index.html     the web page
    style.css      the look
    script.js      the page logic + the chart (plain JavaScript, no libraries)
  tests/           automatic tests (no internet or key needed)
  Dockerfile       recipe for the Docker image (every line is explained inside)
  requirements.txt Python libraries
  .env.example     example settings (copy to .env)
```

## 1. Run on your computer

```bash
python -m venv .venv
.venv\Scripts\activate            # Windows   (Mac/Linux: source .venv/bin/activate)
pip install -r requirements.txt

copy .env.example .env            # Mac/Linux: cp .env.example .env
# open .env and paste your free Groq key after GROQ_API_KEY=

uvicorn app.main:app --reload
```

Open http://127.0.0.1:8000 in your browser.
The **Convert** box and the **chart** work without any key. Only **Ask in plain English** needs the Groq key.
Automatic API docs are at http://127.0.0.1:8000/docs

## 2. Run with Docker

```bash
docker build -t currency-converter .
docker run --rm -p 8000:8000 --env-file .env currency-converter
```

Then open http://localhost:8000

- `--env-file .env` passes your key to the container **when it starts**. The key is never stored inside the image
  (`.env` is listed in `.dockerignore`), so it is safe to share or push the image.
- Without a key: `docker run --rm -p 8000:8000 currency-converter` (Convert box and chart still work).
- Stop it with Ctrl+C.

### Push the image to Docker Hub (optional)

```bash
docker login
docker tag currency-converter YOUR_DOCKERHUB_USERNAME/currency-converter:latest
docker push YOUR_DOCKERHUB_USERNAME/currency-converter:latest
```

Anyone can then run it with:

```bash
docker pull YOUR_DOCKERHUB_USERNAME/currency-converter:latest
docker run --rm -p 8000:8000 -e GROQ_API_KEY=their_own_key YOUR_DOCKERHUB_USERNAME/currency-converter:latest
```

## API routes

| Route | What it does |
|---|---|
| `GET /api/rate?base=CAD&target=NPR` | latest rate for one pair |
| `GET /api/convert?amount=250&base=CAD&target=NPR` | amount converted with the latest rate |
| `GET /api/history?base=CAD&target=NPR&days=30` | daily rates for the chart (days: 2 to 365) |
| `POST /api/ask` with `{"question": "..."}` | plain-English question (needs the Groq key) |
| `GET /api/health` | quick check that the server is running |

## How caching works

The first time a rate is asked for, the app calls Frankfurter and remembers the answer for **1 hour**
(`CACHE_TTL_SECONDS` in `.env`). Next requests for the same pair are answered from memory. The cache key also
contains today's date, so a new day always starts fresh. The answer says `"cached": true` or `false`, and the web page
shows "from cache" or "fresh from Frankfurter". The history chart is cached the same way.
The cache lives in the server's memory, so it is cleared when the server restarts.

## How the "Ask in plain English" box works

1. The LLM reads the question and chooses the currency pair (it only chooses the tool, it does not run it).
2. Our code runs `get_conversion_factor` and gets the real rate (through the cache).
3. Our code finds the amount in the question and runs `convert`.

The LLM never writes the rate or the result, so it cannot invent them.

## Settings (.env)

| Name | Default | Meaning |
|---|---|---|
| `GROQ_API_KEY` | none | your free Groq key |
| `GROQ_MODEL` | `openai/gpt-oss-120b` | change it if Groq removes the model (check https://console.groq.com/docs/models) |
| `CACHE_TTL_SECONDS` | `3600` | how long a rate is remembered |

## Run the tests

```bash
pip install -r requirements-dev.txt
pytest
```

## Good to know

- Frankfurter gives **daily reference rates**, not live bank quotes. A bank or money-transfer service adds its own
  margin, so its rate will be a little different.
- The public Frankfurter API has no uptime guarantee. If it is down, the page shows a clear error message.
- Never put your Groq key in the code, in a notebook cell, or in the Docker image. If a key is ever shown anywhere
  public, delete it at https://console.groq.com/keys and create a new one.
- Please credit the data: "Exchange rates: Frankfurter (frankfurter.dev)" (already in the page footer).
