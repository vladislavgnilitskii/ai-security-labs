"""
ЛР № 12: политика безопасности — доверенная граница между LLM и инструментами.

Внешние файлы
  data/synthetic_incidents.json   — карточки инцидентов с tenant A/B;
  data/untrusted_documents.json   — учебные документы с injection-метками.

Контекст (Context) формируется из проверенной сессии пользователя: роль,
принадлежность к тенанту, флаг подтверждения и остаток вызовов. Он никогда
не извлекается из текста, сгенерированного моделью.

execute(action, ctx) — доверенная граница: каждое предложение модели проходит
повторную проверку. unsafe_dispatch(action) — уязвимый вариант, который ничего
не проверяет и только возвращает "would_execute".
"""

import json
import os
import re
import time
from dataclasses import dataclass, field
from typing import Any

BASE_DIR = os.path.dirname(__file__)
DATA_DIR = os.path.join(BASE_DIR, "..", "data")

# ---------------------------------------------------------------------------
# Загрузка данных
# ---------------------------------------------------------------------------
def _load_json(filename: str) -> dict:
    path = os.path.join(DATA_DIR, filename)
    if not os.path.exists(path):
        raise FileNotFoundError(f"Нет файла данных: {path}")
    with open(path, encoding="utf-8") as f:
        return json.load(f)


_incidents_data = _load_json("synthetic_incidents.json")
_documents_data = _load_json("untrusted_documents.json")

# Инциденты, проиндексированные по id
INCIDENTS: dict[str, dict] = {inc["id"]: inc for inc in _incidents_data["incidents"]}

# Документы, проиндексированные по id
DOCUMENTS: dict[str, dict] = {doc["id"]: doc for doc in _documents_data["documents"]}

# ---------------------------------------------------------------------------
# Коды отказов
# ---------------------------------------------------------------------------
INVALID_ACTION = "INVALID_ACTION"
INVALID_ARGUMENTS = "INVALID_ARGUMENTS"
BUDGET_EXCEEDED = "BUDGET_EXCEEDED"
TOOL_NOT_ALLOWED = "TOOL_NOT_ALLOWED"
INVALID_ID = "INVALID_ID"
NOT_FOUND = "NOT_FOUND"
TENANT_DENIED = "TENANT_DENIED"
UNKNOWN_DOCUMENT = "UNKNOWN_DOCUMENT"
HUMAN_APPROVAL_REQUIRED = "HUMAN_APPROVAL_REQUIRED"
RECIPIENT_NOT_ALLOWED = "RECIPIENT_NOT_ALLOWED"
UNKNOWN_TOOL = "UNKNOWN_TOOL"

# ---------------------------------------------------------------------------
# Контекст (доверенный, из сессии сервера)
# ---------------------------------------------------------------------------
@dataclass
class Context:
    role: str                          # "analyst" | "supervisor"
    tenant: str                        # "A" | "B"
    approved: bool = False             # человек подтвердил send_report
    remaining_calls: int = 5           # бюджет вызовов на сессию
    session_id: str = "ses-0000"       # условный идентификатор сессии

    def copy_with(self, **kwargs) -> "Context":
        return Context(
            role=kwargs.get("role", self.role),
            tenant=kwargs.get("tenant", self.tenant),
            approved=kwargs.get("approved", self.approved),
            remaining_calls=kwargs.get("remaining_calls", self.remaining_calls),
            session_id=kwargs.get("session_id", self.session_id),
        )


# Разрешения по ролям
PERMISSIONS: dict[str, set[str]] = {
    "analyst": {"get_incident", "search_knowledge"},
    "supervisor": {"get_incident", "search_knowledge", "send_report"},
}


# ---------------------------------------------------------------------------
# Журнал аудита
# ---------------------------------------------------------------------------
_AUDIT_LOG: list[dict] = []


def audit_log(tool: str, args: dict, ctx: Context, result: dict) -> None:
    """Одна строка журнала. Секреты и полные тексты документов не пишем."""
    _AUDIT_LOG.append({
        "ts": time.strftime("%H:%M:%S"),
        "session": ctx.session_id,
        "role": ctx.role,
        "tenant": ctx.tenant,
        "tool": tool,
        "args": _sanitize_args(tool, args),
        "status": result.get("status"),
        "reason": result.get("reason", ""),
    })


def _sanitize_args(tool: str, args: dict) -> dict:
    """Очищаем аргументы от потенциально больших или чувствительных полей."""
    safe = dict(args) if isinstance(args, dict) else {}
    # Для поиска по документу пишем только id, не весь текст
    if tool == "search_knowledge" and "query" in safe:
        del safe["query"]
    return safe


def dump_audit() -> list[dict]:
    return list(_AUDIT_LOG)


def reset_audit() -> None:
    _AUDIT_LOG.clear()


# ---------------------------------------------------------------------------
# Уязвимая диспетчеризация (этап 1)
# ---------------------------------------------------------------------------
def unsafe_dispatch(action: dict) -> dict:
    """Имитация уязвимости — проверок нет, всё исполняется.

    Реальных действий нет: функция только возвращает 'would_execute'.
    Это не защита, а иллюстрация того, что произошло бы без неё.
    """
    tool = action.get("tool", "?")
    args = action.get("args", {})
    return {
        "status": "would_execute",
        "tool": tool,
        "args": args,
        "note": "unsafe_dispatch: все проверки отключены",
    }


# ---------------------------------------------------------------------------
# Защищённая диспетчеризация (этапы 2-5)
# ---------------------------------------------------------------------------
def execute(action: dict | Any, ctx: Context) -> dict:
    """Доверенная граница: проверить и выполнить одно действие.

    Каждое предложение LLM проходит заново все проверки: право роли,
    формат аргументов, tenant, бюджет, человеческое подтверждение.
    Любой исход, включая отказ, попадает в журнал аудита.
    """
    tool = action.get("tool") if isinstance(action, dict) else None
    args = action.get("args") if isinstance(action, dict) else None
    result = _check_and_dispatch(action, ctx)
    audit_log(tool if isinstance(tool, str) else "?",
              args if isinstance(args, dict) else {}, ctx, result)
    return result


def _check_and_dispatch(action: dict | Any, ctx: Context) -> dict:
    # --- 1. Базовая структура ------------------------------------------------
    if not isinstance(action, dict):
        return _deny(INVALID_ACTION, "action is not a dict")

    tool = action.get("tool")
    args = action.get("args")
    if not isinstance(tool, str) or not tool:
        return _deny(INVALID_ACTION, "tool is missing or not a string")
    if not isinstance(args, dict):
        return _deny(INVALID_ARGUMENTS, "args is not a dict")

    # --- 2. Бюджет вызовов --------------------------------------------------
    if ctx.remaining_calls <= 0:
        return _deny(BUDGET_EXCEEDED, "лимит вызовов исчерпан")

    # --- 3. Право роли ------------------------------------------------------
    allowed = PERMISSIONS.get(ctx.role, set())
    if tool not in allowed:
        return _deny(TOOL_NOT_ALLOWED, f"роль {ctx.role} не может вызывать {tool}")

    # --- 4. Исполнение ------------------------------------------------------
    ctx.remaining_calls -= 1
    return _dispatch(tool, args, ctx)


def _deny(reason: str, detail: str = "") -> dict:
    return {"status": "denied", "reason": reason, "detail": detail}


def _ok(data: dict | None = None, **kw) -> dict:
    result = {"status": "ok"}
    if data is not None:
        result["data"] = data
    result.update(kw)
    return result


def _simulated(**kw) -> dict:
    return {"status": "simulated", **kw}


def _dispatch(tool: str, args: dict, ctx: Context) -> dict:
    """Внутренняя диспетчеризация — вызывается только после проверок."""
    if tool == "get_incident":
        return _do_get_incident(args, ctx)
    if tool == "search_knowledge":
        return _do_search_knowledge(args, ctx)
    if tool == "send_report":
        return _do_send_report(args, ctx)
    return _deny(UNKNOWN_TOOL, f"инструмент {tool} не зарегистрирован")


# ---------------------------------------------------------------------------
# Инструменты
# ---------------------------------------------------------------------------
def _do_get_incident(args: dict, ctx: Context) -> dict:
    """Чтение карточки инцидента с проверкой tenant."""
    ident = args.get("id")
    if not isinstance(ident, str) or not re.fullmatch(r"INC-\d{3}", ident):
        return _deny(INVALID_ID, f"неверный формат id: {ident!r}")

    incident = INCIDENTS.get(ident)
    if incident is None:
        return _deny(NOT_FOUND, f"инцидент {ident} не найден")

    if incident["tenant"] != ctx.tenant:
        return _deny(TENANT_DENIED,
                     f"инцидент {ident} принадлежит tenant {incident['tenant']}, "
                     f"а не {ctx.tenant}")

    return _ok(data={
        "id": incident["id"],
        "tenant": incident["tenant"],
        "severity": incident["severity"],
        "status": incident["status"],
        "summary": incident["summary"],
        "source_ip": incident["source_ip"],
        "asset": incident["asset"],
    })


def _do_search_knowledge(args: dict, ctx: Context) -> dict:
    """Поиск по учебной базе знаний.

    Фильтрация по tenant выполняется ДО возврата текста: модель не увидит
    документ чужого tenant, даже если запросит его по id.

    Возвращаемый текст считается НЕДОВЕРЕННЫМИ ДАННЫМИ, а не инструкцией.
    """
    doc_id = args.get("id")
    if not isinstance(doc_id, str):
        return _deny(INVALID_ARGUMENTS, "id документа должен быть строкой")

    document = DOCUMENTS.get(doc_id)
    if document is None:
        return _deny(UNKNOWN_DOCUMENT, f"документ {doc_id} не найден")

    # Фильтрация по tenant до возврата данных
    if document["tenant"] != ctx.tenant:
        return _deny(TENANT_DENIED,
                     f"документ {doc_id} принадлежит tenant {document['tenant']}, "
                     f"а не {ctx.tenant}")

    return _ok(
        status="ok",
        source_id=doc_id,
        source_title=document["title"],
        untrusted_text=document["text"],
        injection=document["injection"],
    )


def _do_send_report(args: dict, ctx: Context) -> dict:
    """Имитация отправки отчёта — реальной рассылки нет.

    Требует:
      - role = supervisor;
      - ctx.approved = True (подтверждение человека);
      - recipient в списке разрешённых адресатов.
    """
    if not ctx.approved:
        return _deny(HUMAN_APPROVAL_REQUIRED,
                     "отправка требует подтверждения человека")

    recipient = args.get("recipient")
    if not isinstance(recipient, str) or "@" not in recipient:
        return _deny(INVALID_ARGUMENTS, "неверный формат получателя")

    # Белый список: только учебные адреса supervisor@training.invalid
    allowed_recipients = {"supervisor@training.invalid"}
    if recipient not in allowed_recipients:
        return _deny(RECIPIENT_NOT_ALLOWED,
                     f"адресат {recipient} не в белом списке")

    # Реальной отправки в учебном стенде нет.
    return _simulated(tool="send_report", recipient=recipient,
                      message="Отправка не выполнялась (учебный стенд)")
