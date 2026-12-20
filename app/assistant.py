"""The AI part: ask a question in plain English, e.g. "How many NPR for 250 CAD?"

Same idea as the notebook:
  1. The LLM (Groq, free) reads the question and chooses the tool + currency pair.
  2. Our code runs the tool and gets the REAL rate (the LLM never invents a rate).
  3. Our code finds the amount in the question and does the maths.
"""
import json
import os
import re
from typing import Annotated

from langchain_core.messages import HumanMessage, SystemMessage
from langchain_core.tools import InjectedToolArg, tool
from langchain_groq import ChatGroq

from . import rates

MODEL_NAME = os.getenv("GROQ_MODEL", "openai/gpt-oss-120b")

SYSTEM_PROMPT = (
    "You are a currency conversion assistant. Never guess or remember exchange rates. "
    "Always call get_conversion_factor with the base and target currency to get the latest rate. "
    "Currency codes are 3-letter ISO codes (CAD = Canadian dollar, NPR = Nepalese rupee, "
    "USD = US dollar, EUR = euro, INR = Indian rupee). One currency pair per question."
)


class AssistantError(Exception):
    def __init__(self, message: str, status: int = 502):
        super().__init__(message)
        self.status = status


# ---------------------------------------------------------------- tools
@tool
def get_conversion_factor(base_currency: str, target_currency: str) -> dict:
    """Fetch the latest exchange rate from base_currency to target_currency.
    Use 3-letter ISO currency codes such as CAD, NPR, USD, EUR, INR."""
    try:
        info = rates.get_rate(base_currency, target_currency)    # uses the cache
    except rates.RateError as e:
        return {"error": str(e)}
    return {"base": info["base"], "target": info["target"],
            "conversion_rate": info["rate"], "rate_date": info["rate_date"]}


@tool
def convert(base_currency_value: float, conversion_rate: Annotated[float, InjectedToolArg]) -> float:
    """Given a conversion rate and an amount in the base currency,
    calculate the amount in the target currency."""
    return round(base_currency_value * conversion_rate, 2)


# ---------------------------------------------------------------- LLM (created on first use)
_llm_with_tools = None


def _get_llm():
    global _llm_with_tools
    if _llm_with_tools is None:
        if not os.getenv("GROQ_API_KEY"):
            raise AssistantError(
                "The AI question box needs a free Groq key. Set GROQ_API_KEY on the server "
                "(get one at https://console.groq.com/keys). The Convert box works without it.", 503)
        llm = ChatGroq(model=MODEL_NAME, temperature=0)
        _llm_with_tools = llm.bind_tools([get_conversion_factor, convert])
    return _llm_with_tools


# ---------------------------------------------------------------- the assistant
AMOUNT_PATTERN = re.compile(r"\d+(?:,\d{3})*(?:\.\d+)?")


def ask(question: str) -> dict:
    llm = _get_llm()
    messages = [SystemMessage(SYSTEM_PROMPT), HumanMessage(question)]

    # Step 1: the LLM chooses the tool (it does not run it)
    try:
        ai_message = llm.invoke(messages)
    except Exception as e:      # wrong key, limit reached, Groq down ...
        raise AssistantError(f"The AI service could not answer: {type(e).__name__}: {str(e)[:200]}", 502)

    rate_calls = [c for c in ai_message.tool_calls if c["name"] == "get_conversion_factor"]
    if not rate_calls:
        text = (ai_message.content or "").strip()
        return {"answer": text or "I could not tell which currencies you mean. Try: Convert 100 CAD to NPR.",
                "data": None}

    # Step 2: run the rate tool ourselves
    tool_message = get_conversion_factor.invoke(rate_calls[0])
    result = json.loads(tool_message.content)
    if "error" in result:
        raise rates.RateError(result["error"], 400)

    rate = result["conversion_rate"]
    base, target = result["base"], result["target"]

    # Step 3: find the amount in the question
    match = AMOUNT_PATTERN.search(question)
    if not match:
        return {"answer": f"1 {base} = {rate} {target} (date: {result['rate_date']})",
                "data": {"base": base, "target": target, "rate": rate, "rate_date": result["rate_date"],
                         "amount": 1, "result": rate}}
    amount = float(match.group().replace(",", ""))

    # Step 4: do the maths with the convert tool
    converted = convert.invoke({"base_currency_value": amount, "conversion_rate": rate})

    return {
        "answer": (f"Exchange rate: 1 {base} = {rate} {target}\n"
                   f"Date: {result['rate_date']}\n"
                   f"Converted amount: {amount} {base} = {converted} {target}"),
        "data": {"base": base, "target": target, "rate": rate, "rate_date": result["rate_date"],
                 "amount": amount, "result": converted},
    }
