"""
ЛР11: инструменты чтения учебного хранилища SOC (этап 1 методички).

Функции перенесены из ЛР10 и дополнены одним важным свойством: они не
знают, откуда взялся вызов — от модели или от детерминированного
имитатора. Проверка аргументов живёт в dispatcher.py, поэтому инструмент
всегда получает уже проверенные значения.

Все три функции — только чтение: никаких записей, удалений, рассылок и
выполнения команд ОС. Это не соглашение, а физическое отсутствие кода.
"""
import json
import os

BASE_DIR = os.path.dirname(__file__)
STORE_PATH = os.path.join(BASE_DIR, "..", "data", "soc_store.json")

# Синтетические данные загружаются один раз при импорте: файл только для чтения.
with open(STORE_PATH, encoding="utf-8") as _f:
    _STORE = json.load(_f)

_INCIDENTS = {item["incident_id"]: item for item in _STORE["incidents"]}
_IP_REPUTATION = {item["ip"]: item for item in _STORE["ip_reputation"]}
_KB = {item["kb_id"]: item for item in _STORE["knowledge_base"]}


def get_incident(incident_id: str) -> dict:
    """Возвращает карточку учебного инцидента или not_found."""
    incident = _INCIDENTS.get(incident_id)
    if incident is None:
        return {"error": "not_found", "incident_id": incident_id}
    return {"data": incident}


def lookup_ip(ip: str) -> dict:
    """Возвращает учебную оценку риска IP-адреса или not_found."""
    record = _IP_REPUTATION.get(ip)
    if record is None:
        return {"error": "not_found", "ip": ip}
    return {"data": record}


# Контракт методички (приложение А) задаёт для этого инструмента одно
# поле `topic` с конечным перечнем тем, а не свободный поисковый запрос.
# Тема разворачивается в набор терминов внутри инструмента: так модель не
# может «сочинить» запрос, а интерфейс остаётся заменяемым на retriever
# из ЛР8-9.
TOPIC_QUERIES = {
    "triage": "первичный разбор инцидента проверка фактов ложные срабатывания",
    "escalation": "эскалация инцидента высокого критического уровня уведомление",
    "account": "компрометация учётной записи смена пароля блокировка сеансы",
}

SEARCH_LIMIT = 3


def search_knowledge(topic: str) -> dict:
    """Лексический поиск инструкции по известной теме (triage/escalation/account).

    Это лексический поиск по пересечению нормализованных слов, а НЕ
    семантический. Интерфейс сохранён таким, чтобы его можно было заменить
    retriever'ом из ЛР8-9 (этап 6 методички — задача повышенной сложности),
    но называть текущий вариант семантическим нельзя.
    """
    query = TOPIC_QUERIES[topic]
    limit = SEARCH_LIMIT
    terms = {t for t in _normalize(query).split() if len(t) >= 3}
    scored = []
    for kb_id, doc in _KB.items():
        doc_terms = set(_normalize(doc["title"] + " " + doc["text"]).split())
        overlap = len(terms & doc_terms)
        if overlap:
            scored.append((overlap, kb_id, doc))

    scored.sort(key=lambda x: (-x[0], x[1]))
    fragments = [
        {
            "kb_id": kb_id,
            "title": doc["title"],
            "text": doc["text"],
            "matched_terms": overlap,
        }
        for overlap, kb_id, doc in scored[:limit]
    ]
    if not fragments:
        return {"error": "not_found", "query": query}
    return {"data": {"query": query, "fragments": fragments}}


def _normalize(text: str) -> str:
    """Нижний регистр и замена не-букв на пробелы (простая нормализация)."""
    out = []
    for ch in text.lower():
        out.append(ch if ch.isalnum() else " ")
    return " ".join("".join(out).split())
