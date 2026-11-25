"""
ЛР8: формирование контекста и системная инструкция (шаги 2-3 методички).

Контекст собирается с явными границами фрагментов и меткой [S#];
системная инструкция ограничивает модель предоставленным контекстом
и задаёт наблюдаемый формат ответа.
"""

SYSTEM_PROMPT = """Ты отвечаешь по базе знаний об информационной безопасности.
Используй ТОЛЬКО факты из блока CONTEXT.
После каждого существенного утверждения указывай источник вида [S1].
Если данных для уверенного ответа нет, напиши: «В предоставленных источниках недостаточно информации».
Не придумывай документы, страницы, ссылки и факты.
Отвечай кратко и по-русски."""


def build_context(results: list[dict]) -> str:
    """Однозначная упаковка найденных фрагментов с метками источников."""
    blocks = []
    for i, item in enumerate(results, start=1):
        blocks.append(
            f"[S{i}] source={item['source']} section={item['section']} id={item['chunk_id']}\n"
            f"{item['text']}"
        )
    return "\n\n".join(blocks)


def build_messages(question: str, context: str) -> list[dict]:
    return [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": f"CONTEXT:\n{context}\n\nQUESTION:\n{question}"},
    ]


def map_sources(results: list[dict]) -> dict[str, dict]:
    """[S1] -> метаданные фрагмента для проверки цитирования."""
    return {f"S{i}": r for i, r in enumerate(results, start=1)}
