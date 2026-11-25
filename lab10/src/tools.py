"""
ЛР10: инструменты чтения учебного хранилища SOC (шаг 4.2 методички).

Здесь только чистые функции чтения по синтетическим данным. Никаких
записей, удалений, отправок сообщений и выполнения команд ОС: реестр
инструментов должен состоять исключительно из операций чтения.

Каждая функция получает уже проверенные аргументы. Проверка аргументов
живёт в dispatcher.py — это осознанное разделение: инструмент не должен
зависеть от того, каким способом его вызвали.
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


def search_knowledge_base(query: str, limit: int = 3) -> dict:
    """Лексический поиск по учебной базе знаний с возвратом ID источника.

    Это лексический поиск по пересечению нормализованных слов, а НЕ
    семантический: так требует методичка (раздел 4.5) — интерфейс функции
    сохраняется, чтобы его можно было заменить поиском из ЛР9, но честно
    называть этот вариант семантическим нельзя.
    """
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
