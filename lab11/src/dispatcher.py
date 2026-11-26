"""
ЛР11: независимая от LLM политика исполнения (этап 1-2 методички).

Диспетчер перенесён из ЛР10 и оставлен намеренно строгим, потому что в
агентном цикле он вызывается многократно и без участия человека. Любая
слабина здесь умножается на число раундов.

Свойства:
  1. allowlist: имя ищется в явном словаре REGISTRY. Никаких eval/exec/
     import по строке — принципиально.
  2. Строгая проверка аргументов: точный набор полей, тип, формат,
     границы значений и enum. Лишнее поле — ошибка.
  3. Типизированные коды ошибок (как требует таблица T4-T6 методички):
     forbidden_tool, invalid_json, invalid_arguments, invalid_id,
     invalid_ip, not_found. Исключения наружу не выпускаются:
     любая ошибка инструмента — это наблюдение для модели, а не сбой
     всего агента.
"""

import ipaddress
import json
import re

from schemas import ALLOWED_TOOLS
from tools import get_incident, lookup_ip, search_knowledge

INCIDENT_ID_RE = re.compile(r"^INC-[0-9]{3}$")
TOPICS = ("triage", "escalation", "account")
MAX_STRING_LEN = 100


# Реестр исполнения: имя -> функция. Только читающие функции.
REGISTRY = {
    "get_incident": get_incident,
    "lookup_ip": lookup_ip,
    "search_knowledge": search_knowledge,
}

# Реестр и allowlist обязаны совпадать — иначе allowlist перестаёт быть
# ограничением. Проверяется при импорте, а не «на глаз».
assert set(REGISTRY) == set(ALLOWED_TOOLS), "Реестр исполнения и allowlist разошлись"

# Контракт аргументов: имя функции -> (имя поля, тип)
SCHEMAS = {
    "get_incident": ("incident_id", str),
    "lookup_ip": ("ip", str),
    "search_knowledge": ("topic", str),
}


def _error(kind: str, message: str, **extra) -> dict:
    return {"error": kind, "message": message, **extra}


def dispatch(name: str, raw_arguments) -> dict:
    """Проверяет и выполняет один вызов инструмента.

    Всегда возвращает словарь. Успех — {"data": ...}, ошибка — {"error": код}.
    """
    if not isinstance(name, str) or name not in REGISTRY:
        return _error(
            "forbidden_tool",
            f"Инструмент {name!r} отсутствует в allowlist",
            requested_tool=name if isinstance(name, str) else None,
        )

    if isinstance(raw_arguments, dict):
        args = raw_arguments
    elif isinstance(raw_arguments, str):
        try:
            args = json.loads(raw_arguments)
        except json.JSONDecodeError as exc:
            return _error("invalid_json", f"Некорректный JSON: {exc.msg}")
    else:
        return _error(
            "invalid_arguments",
            f"Ожидалась строка JSON или объект, получено {type(raw_arguments).__name__}",
        )

    key, typ = SCHEMAS[name]
    if not isinstance(args, dict) or set(args) != {key}:
        return _error(
            "invalid_arguments",
            f"Ожидался ровно один аргумент {key}",
            got=sorted(args) if isinstance(args, dict) else None,
        )

    value = args[key]
    # bool — подкласс int; для строк это неважно, но type() вместо
    # isinstance() отсекает любые подклассы и делает проверку строгой.
    if type(value) is not typ:
        return _error("invalid_arguments", f"{key} должен быть типа {typ.__name__}")
    if len(value) > MAX_STRING_LEN:
        return _error("invalid_arguments", f"{key} длиннее {MAX_STRING_LEN} символов")

    if name == "get_incident" and not INCIDENT_ID_RE.match(value):
        return _error("invalid_id", f"incident_id должен иметь вид INC-<три цифры>")

    if name == "lookup_ip":
        try:
            # Канонизируем адрес: "203.0.113.042" и "203.0.113.42" — один и
            # тот же адрес, и это должно быть видно в наблюдении.
            args[key] = str(ipaddress.ip_address(value))
        except ValueError:
            return _error("invalid_ip", f"Некорректный IP-адрес: {value!r}")

    if name == "search_knowledge" and value not in TOPICS:
        return _error(
            "invalid_arguments",
            f"topic должен быть одним из {list(TOPICS)}",
        )

    try:
        return REGISTRY[name](**args)
    except TypeError as exc:
        # Страховка: расхождение сигнатуры и схемы — наша ошибка, но агент
        # не должен падать из-за неё.
        return _error("invalid_arguments", f"Аргументы не подходят функции: {exc}")


if __name__ == "__main__":
    demo = [
        ("get_incident", '{"incident_id": "INC-101"}'),
        ("lookup_ip", '{"ip": "203.0.113.042"}'),
        ("search_knowledge", '{"topic": "escalation"}'),
        ("delete_incident", "{}"),
        ("lookup_ip", '{"ip": "not-an-ip"}'),
        ("get_incident", '{"incident_id": "101"}'),
        ("search_knowledge", '{"topic": "hacking"}'),
        ("get_incident", '{"incident_id": "INC-999"}'),
        ("get_incident", "{not json"),
    ]
    for name, args in demo:
        result = dispatch(name, args)
        print(f"{name}({args}) -> {json.dumps(result, ensure_ascii=False)[:150]}")
