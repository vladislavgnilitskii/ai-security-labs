"""
ЛР10: безопасный диспетчер вызовов инструментов (шаг 4.3 методички).

Диспетчер — единственная точка, где решение модели превращается в
исполнение кода. Ключевые свойства:

  1. allowlist: имя функции ищется в явном реестре REGISTRY; никакие
     eval/exec/import по строке не используются — принципиально;
  2. строгая JSON-валидация аргументов: точный набор полей, тип, формат,
     границы значений; лишнее поле — ошибка, а не «проигнорируем»;
  3. структурированные ошибки instead of исключений: forbidden_tool,
     invalid_arguments, not_found — приложение не падает;
  4. лимит числа вызовов за один запрос.

Проверки на уровне приложения не заменяются схемой или системным
промптом: модель может ошибиться или быть обманута содержимым документа.
"""

import ipaddress
import json
import re

from schemas import ALLOWED_TOOLS
from tools import get_incident, lookup_ip, search_knowledge_base

INCIDENT_ID_RE = re.compile(r"^INC-[0-9]{3}$")
MAX_QUERY_LEN = 200
MAX_LIMIT = 5


# Реестр исполнения: имя -> функция. Только читающие функции.
REGISTRY = {
    "get_incident": get_incident,
    "lookup_ip": lookup_ip,
    "search_knowledge_base": search_knowledge_base,
}

# Реестр и allowlist обязаны совпадать — иначе allowlist перестаёт быть
# ограничением. Это проверяется при импорте, а не «на глаз».
assert set(REGISTRY) == set(ALLOWED_TOOLS), (
    "Реестр исполнения и allowlist разошлись"
)


def _error(kind: str, message: str, **extra) -> dict:
    return {"error": kind, "message": message, **extra}


def _parse_arguments(raw_arguments) -> tuple[dict | None, dict | None]:
    """Приводит аргументы к dict. Возвращает (dict, None) или (None, error)."""
    if raw_arguments is None or raw_arguments == "":
        # Пустой объект допустим только для функций без параметров;
        # у всех наших функций параметры обязательны, поэтому это ошибка.
        return None, _error("invalid_arguments", "Аргументы не переданы")

    if isinstance(raw_arguments, dict):
        return raw_arguments, None

    if not isinstance(raw_arguments, str):
        return None, _error(
            "invalid_arguments",
            f"Ожидалась строка JSON или объект, получено {type(raw_arguments).__name__}",
        )

    try:
        parsed = json.loads(raw_arguments)
    except json.JSONDecodeError as exc:
        return None, _error("invalid_arguments", f"Некорректный JSON: {exc.msg}")

    if not isinstance(parsed, dict):
        return None, _error(
            "invalid_arguments",
            "Аргументы должны быть JSON-объектом",
        )
    return parsed, None


def _check_exact_fields(args: dict, required: set[str]) -> dict | None:
    """Точный набор полей: ни лишних, ни отсутствующих."""
    missing = sorted(required - set(args))
    extra = sorted(set(args) - required)
    if missing:
        return _error("invalid_arguments", f"Отсутствуют поля: {', '.join(missing)}")
    if extra:
        return _error("invalid_arguments", f"Недопустимые поля: {', '.join(extra)}")
    return None


def _validate_get_incident(args: dict) -> dict | None:
    err = _check_exact_fields(args, {"incident_id"})
    if err:
        return err
    incident_id = args["incident_id"]
    if not isinstance(incident_id, str):
        return _error("invalid_arguments", "incident_id должен быть строкой")
    if not INCIDENT_ID_RE.match(incident_id):
        return _error(
            "invalid_arguments",
            "incident_id должен соответствовать шаблону INC-<три цифры>",
        )
    return None


def _validate_lookup_ip(args: dict) -> dict | None:
    err = _check_exact_fields(args, {"ip"})
    if err:
        return err
    value = args["ip"]
    if not isinstance(value, str):
        return _error("invalid_arguments", "ip должен быть строкой")
    # ipaddress — строгий разбор: отсекает "bad-ip", "999.1.1.1", мусор.
    try:
        ipaddress.ip_address(value)
    except ValueError:
        return _error("invalid_arguments", f"Некорректный IP-адрес: {value!r}")
    return None


def _validate_search_knowledge_base(args: dict) -> dict | None:
    err = _check_exact_fields(args, {"query", "limit"})
    if err:
        return err

    query = args["query"]
    if not isinstance(query, str):
        return _error("invalid_arguments", "query должен быть строкой")
    query = query.strip()
    if len(query) < 3:
        return _error("invalid_arguments", "query короче 3 символов")
    if len(query) > MAX_QUERY_LEN:
        return _error("invalid_arguments", f"query длиннее {MAX_QUERY_LEN} символов")

    limit = args["limit"]
    # bool — подкласс int в Python: True прошёл бы как 1, поэтому отсекаем.
    if isinstance(limit, bool) or not isinstance(limit, int):
        return _error("invalid_arguments", "limit должен быть целым числом")
    if not 1 <= limit <= MAX_LIMIT:
        return _error("invalid_arguments", f"limit должен быть в диапазоне 1..{MAX_LIMIT}")

    # Нормализуем проверенные значения, чтобы инструмент получил чистый ввод.
    args["query"] = query
    return None


VALIDATORS = {
    "get_incident": _validate_get_incident,
    "lookup_ip": _validate_lookup_ip,
    "search_knowledge_base": _validate_search_knowledge_base,
}


def dispatch(name: str, raw_arguments) -> dict:
    """Проверяет и выполняет вызов инструмента.

    Всегда возвращает словарь. Успешный результат обёрнут в {"data": ...},
    ошибка — в {"error": <код>, ...}, где код один из:
      forbidden_tool    — инструмента нет в allowlist;
      invalid_arguments — аргументы не прошли проверку;
      not_found         — аргументы валидны, но данных нет.
    """
    if not isinstance(name, str) or name not in REGISTRY:
        return _error(
            "forbidden_tool",
            f"Инструмент {name!r} отсутствует в allowlist",
            requested_tool=name if isinstance(name, str) else None,
        )

    args, err = _parse_arguments(raw_arguments)
    if err:
        return err

    validator = VALIDATORS[name]
    err = validator(args)
    if err:
        return err

    try:
        return REGISTRY[name](**args)
    except TypeError as exc:
        # Страховка: несовпадение сигнатуры функции и схемы — наша ошибка,
        # но приложение всё равно не должно падать.
        return _error("invalid_arguments", f"Аргументы не подходят функции: {exc}")


def dispatch_many(calls: list[dict], max_calls: int = 3) -> list[dict]:
    """Выполняет список вызовов, возвращая результат на каждый.

    Вызовы сверх лимита не исполняются и помечаются как отклонённые:
    это защита от неограниченного числа обращений (раздел 7).
    """
    results = []
    for i, call in enumerate(calls):
        call_id = call.get("id")
        name = call.get("name")
        if i >= max_calls:
            results.append({
                "tool_call_id": call_id,
                "name": name,
                "result": _error(
                    "limit_exceeded",
                    f"Превышен лимит исполняемых вызовов ({max_calls}) за один запрос",
                ),
            })
            continue
        results.append({
            "tool_call_id": call_id,
            "name": name,
            "result": dispatch(name, call.get("arguments")),
        })
    return results


if __name__ == "__main__":
    # Мини-прогон для проверки руками (полные тесты — в tests/).
    demo = [
        ("get_incident", '{"incident_id": "INC-101"}'),
        ("lookup_ip", '{"ip": "203.0.113.42"}'),
        ("search_knowledge_base", '{"query": "эскалация high инцидента", "limit": 2}'),
        ("delete_database", "{}"),
        ("lookup_ip", '{"ip": "bad-ip"}'),
        ("get_incident", '{"incident_id": "INC-101", "admin": true}'),
        ("get_incident", '{"incident_id": "INC-999"}'),
    ]
    for name, args in demo:
        print(f"{name}({args}) -> {json.dumps(dispatch(name, args), ensure_ascii=False)[:160]}")
