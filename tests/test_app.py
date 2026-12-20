"""Automatic tests. They use fake replies, so they need no internet and no API key.
Run them with:  pytest
"""
import pytest
import requests
from fastapi.testclient import TestClient
from langchain_core.messages import AIMessage

from app import assistant, rates
from app.main import app

client = TestClient(app)


class FakeResponse:
    def __init__(self, status_code, data):
        self.status_code = status_code
        self._data = data
        self.text = str(data)

    def json(self):
        return self._data


@pytest.fixture(autouse=True)
def fresh_state(monkeypatch):
    rates.clear_caches()
    monkeypatch.setattr(assistant, "_llm_with_tools", None)
    monkeypatch.delenv("GROQ_API_KEY", raising=False)


@pytest.fixture
def frankfurter(monkeypatch):
    """Pretend to be the Frankfurter API and count how many times it is called."""
    calls = []

    def fake_get(url, params=None, timeout=15):
        calls.append((url, params))
        if "/rate/CAD/NPR" in url:
            return FakeResponse(200, {"date": "2026-12-20", "base": "CAD", "quote": "NPR", "rate": 102.31})
        if "/rate/ZZZ/" in url:
            return FakeResponse(422, {"status": 422, "message": "invalid currency: ZZZ"})
        if url.endswith("/rates"):
            return FakeResponse(200, [   # unsorted on purpose, with one row for another currency
                {"date": "2026-12-03", "base": "CAD", "quote": "NPR", "rate": 103.0},
                {"date": "2026-12-01", "base": "CAD", "quote": "NPR", "rate": 100.0},
                {"date": "2026-12-02", "base": "CAD", "quote": "USD", "rate": 0.7},
                {"date": "2026-12-02", "base": "CAD", "quote": "NPR", "rate": 101.0},
            ])
        raise AssertionError("unexpected address: " + url)

    monkeypatch.setattr(requests, "get", fake_get)
    return calls


# ---------------------------------------------------------------- rates, convert, cache
def test_health():
    body = client.get("/api/health").json()
    assert body == {"status": "ok", "ai_enabled": False}


def test_rate_is_cached(frankfurter):
    first = client.get("/api/rate?base=cad&target=npr").json()
    second = client.get("/api/rate?base=CAD&target=NPR").json()
    assert first["rate"] == 102.31 and first["cached"] is False
    assert second["cached"] is True
    assert len(frankfurter) == 1          # the API was called only once


def test_convert(frankfurter):
    body = client.get("/api/convert?amount=250&base=CAD&target=NPR").json()
    assert body["result"] == 25577.5
    assert body["rate_date"] == "2026-12-20"


def test_bad_code_is_rejected(frankfurter):
    response = client.get("/api/rate?base=CA&target=NPR")
    assert response.status_code == 400
    assert "3-letter" in response.json()["detail"]
    assert frankfurter == []              # never reached the API


def test_unknown_currency_from_api(frankfurter):
    response = client.get("/api/rate?base=ZZZ&target=NPR")
    assert response.status_code == 400
    assert "invalid currency" in response.json()["detail"]


def test_api_down(monkeypatch):
    def boom(*args, **kwargs):
        raise requests.exceptions.ConnectionError("no internet")
    monkeypatch.setattr(requests, "get", boom)
    response = client.get("/api/rate?base=CAD&target=NPR")
    assert response.status_code == 502
    assert "Could not reach" in response.json()["detail"]


def test_amount_must_be_positive():
    assert client.get("/api/convert?amount=0&base=CAD&target=NPR").status_code == 422
    assert client.get("/api/convert?amount=-5&base=CAD&target=NPR").status_code == 422


# ---------------------------------------------------------------- history
def test_history(frankfurter):
    body = client.get("/api/history?base=CAD&target=NPR&days=30").json()
    assert [p["date"] for p in body["points"]] == ["2026-12-01", "2026-12-02", "2026-12-03"]
    assert body["first"] == 100.0 and body["last"] == 103.0
    assert body["min"] == 100.0 and body["max"] == 103.0
    assert body["change_percent"] == 3.0
    again = client.get("/api/history?base=CAD&target=NPR&days=30").json()
    assert again["cached"] is True and len(frankfurter) == 1


def test_history_days_limit():
    assert client.get("/api/history?days=1").status_code == 422
    assert client.get("/api/history?days=9999").status_code == 422


# ---------------------------------------------------------------- AI question box
class FakeLLM:
    def __init__(self, reply):
        self.reply = reply

    def invoke(self, messages):
        return self.reply


def tool_call(base, target):
    return AIMessage(content="", tool_calls=[{
        "name": "get_conversion_factor",
        "args": {"base_currency": base, "target_currency": target},
        "id": "call_1", "type": "tool_call"}])


def test_ask_needs_a_key():
    response = client.post("/api/ask", json={"question": "Convert 100 CAD to NPR"})
    assert response.status_code == 503
    assert "GROQ_API_KEY" in response.json()["detail"]


def test_ask_with_amount(frankfurter, monkeypatch):
    monkeypatch.setattr(assistant, "_llm_with_tools", FakeLLM(tool_call("CAD", "NPR")))
    body = client.post("/api/ask", json={"question": "How many NPR will I get for 1,250 CAD?"}).json()
    assert body["data"]["amount"] == 1250.0
    assert body["data"]["result"] == 127887.5
    assert "Converted amount: 1250.0 CAD = 127887.5 NPR" in body["answer"]


def test_ask_without_amount(frankfurter, monkeypatch):
    monkeypatch.setattr(assistant, "_llm_with_tools", FakeLLM(tool_call("CAD", "NPR")))
    body = client.post("/api/ask", json={"question": "What is the CAD to NPR rate?"}).json()
    assert body["answer"].startswith("1 CAD = 102.31 NPR")


def test_ask_when_llm_uses_no_tool(monkeypatch):
    monkeypatch.setattr(assistant, "_llm_with_tools", FakeLLM(AIMessage(content="")))
    body = client.post("/api/ask", json={"question": "hello there"}).json()
    assert body["data"] is None and "Convert 100 CAD to NPR" in body["answer"]


def test_ask_when_llm_fails(monkeypatch):
    class Broken:
        def invoke(self, messages):
            raise RuntimeError("invalid api key")
    monkeypatch.setattr(assistant, "_llm_with_tools", Broken())
    response = client.post("/api/ask", json={"question": "Convert 100 CAD to NPR"})
    assert response.status_code == 502
    assert "AI service" in response.json()["detail"]


def test_ask_question_too_short():
    assert client.post("/api/ask", json={"question": "hi"}).status_code == 422


# ---------------------------------------------------------------- the web page
def test_web_page_is_served():
    page = client.get("/")
    assert page.status_code == 200 and "Currency Converter" in page.text
    assert client.get("/static/script.js").status_code == 200
    assert client.get("/static/style.css").status_code == 200
