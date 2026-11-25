"""
ЛР8: единая точка обращения к LLM (шаг 4 методички).

Провайдер вынесен в отдельную функцию, чтобы RAG-логика не зависела
от конкретного API. Ключ читается из .env, в код не попадает.
"""
import os

from dotenv import load_dotenv
from openai import OpenAI

load_dotenv(os.path.join(os.path.dirname(__file__), "..", ".env"))

BASE_URL = os.getenv("LLM_BASE_URL", "https://openrouter.ai/api/v1")
API_KEY = os.getenv("LLM_API_KEY", "")
MODEL = os.getenv("LLM_MODEL", "nvidia/nemotron-3.5-super-vl:free")

_client = OpenAI(base_url=BASE_URL, api_key=API_KEY, timeout=120.0)

# Нижняя граница бюджета вывода: рассуждающей модели нужно место на reasoning
# плюс на сам ответ (эмпирически проверено: 300 токенов -> пустой content).
MIN_MAX_TOKENS = 1600


def llm_chat(messages: list[dict], temperature: float = 0.1,
             max_tokens: int = 900) -> str:
    """Возвращает текст ответа модели (без блока 'рассуждений').

    Важно: выбранная модель nvidia/nemotron-3.5-super-vl — рассуждающая:
    она тратит заметную часть бюджета токенов на reasoning, и при слишком
    маленьком max_tokens видимый content оказывается пустым
    (finish_reason='length'). Поэтому все вызовы проходят через эту функцию
    с нижней границей бюджета: иначе модель-судья возвращает пустую строку.
    """
    # Если модель обрезалась на reasoning (пустой content при
    # finish_reason='length'), пробуем ещё раз с большим бюджетом: длина
    # рассуждений меняется от запроса к запросу и заранее непредсказуема.
    for budget in (max_tokens, 3000, 6000):
        response = _client.chat.completions.create(
            model=MODEL,
            messages=messages,
            temperature=temperature,
            max_tokens=max(budget, MIN_MAX_TOKENS),
        )
        choice = response.choices[0]
        content = (choice.message.content or "").strip()
        if content or choice.finish_reason != "length":
            return content
    return ""


if __name__ == "__main__":
    print("model:", MODEL)
    print(llm_chat([{"role": "user", "content": "Ответь одним словом: работает?"}]))
