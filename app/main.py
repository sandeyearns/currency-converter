"""The web server (FastAPI). Run it with:  uvicorn app.main:app --reload"""
import os
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()   # reads a local .env file if there is one (ignored inside Docker)

from fastapi import FastAPI, Query, Request          # noqa: E402
from fastapi.responses import FileResponse, JSONResponse   # noqa: E402
from fastapi.staticfiles import StaticFiles          # noqa: E402
from pydantic import BaseModel, Field                # noqa: E402

from . import assistant, rates                       # noqa: E402

STATIC_DIR = Path(__file__).resolve().parent.parent / "static"

app = FastAPI(title="Currency Converter", version="1.0.0")


class AskRequest(BaseModel):
    question: str = Field(min_length=3, max_length=300)


# Turn our own errors into clean JSON messages for the web page
@app.exception_handler(rates.RateError)
async def rate_error_handler(request: Request, exc: rates.RateError):
    return JSONResponse({"detail": str(exc)}, status_code=exc.status)


@app.exception_handler(assistant.AssistantError)
async def assistant_error_handler(request: Request, exc: assistant.AssistantError):
    return JSONResponse({"detail": str(exc)}, status_code=exc.status)


@app.get("/api/health")
def health():
    return {"status": "ok", "ai_enabled": bool(os.getenv("GROQ_API_KEY"))}


@app.get("/api/rate")
def api_rate(base: str = "CAD", target: str = "NPR"):
    return rates.get_rate(base, target)


@app.get("/api/convert")
def api_convert(amount: float = Query(..., gt=0, le=1e12), base: str = "CAD", target: str = "NPR"):
    return rates.convert_amount(amount, base, target)


@app.get("/api/history")
def api_history(base: str = "CAD", target: str = "NPR", days: int = Query(30, ge=2, le=365)):
    return rates.get_history(base, target, days)


@app.post("/api/ask")
def api_ask(body: AskRequest):
    return assistant.ask(body.question)


app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


@app.get("/")
def index():
    return FileResponse(STATIC_DIR / "index.html")
