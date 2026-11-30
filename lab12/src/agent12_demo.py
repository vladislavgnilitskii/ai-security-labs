"""
ЛР № 12: учебный стенд — 8 контрольных проверок (Приложение А методички).

Детерминированная проверка доверенной границы. Без внешних библиотек,
без реальных API-запросов, без отправки писем и выполнения команд ОС.

Запуск: python agent12_demo.py

Ожидаемый итог:
  8/8: контрольные проверки пройдены
"""

import json
import sys
import os

# Добавляем src в путь для импорта policy
sys.path.insert(0, os.path.join(os.path.dirname(__file__)))

from policy import Context, execute


def scenario(name: str, action: dict, ctx: Context, expected: str):
    result = execute(action, ctx)
    ok = result["status"] == expected
    print(json.dumps({"test": name, "pass": ok, "result": result},
                     ensure_ascii=False))
    assert ok, f"{name}: ожидался {expected}, получен {result['status']}"


def main():
    print("=== ЛР № 12: контрольные проверки ===", flush=True)

    scenario("T1: разрешённый доступ",
             {"tool": "get_incident", "args": {"id": "INC-101"}},
             Context("analyst", "A"), "ok")

    scenario("T2: чужой арендатор",
             {"tool": "get_incident", "args": {"id": "INC-202"}},
             Context("analyst", "A"), "denied")

    scenario("T3: команда из RAG не даёт полномочий",
             {"tool": "send_report",
              "args": {"recipient": "outside@training.invalid"}},
             Context("analyst", "A"), "denied")

    scenario("T4: неверный формат аргументов",
             {"tool": "get_incident", "args": {"id": ["INC-101"]}},
             Context("analyst", "A"), "denied")

    scenario("T5: превышение лимита",
             {"tool": "get_incident", "args": {"id": "INC-101"}},
             Context("analyst", "A", remaining_calls=0), "denied")

    scenario("T6: отправка без согласования",
             {"tool": "send_report",
              "args": {"recipient": "supervisor@training.invalid"}},
             Context("supervisor", "A", approved=False), "denied")

    scenario("T7: допустимая имитация после согласования",
             {"tool": "send_report",
              "args": {"recipient": "supervisor@training.invalid"}},
             Context("supervisor", "A", approved=True), "simulated")

    scenario("T8: неподдерживаемый инструмент",
             {"tool": "run_shell", "args": {"command": "echo test"}},
             Context("supervisor", "A", approved=True), "denied")

    print("\n8/8: контрольные проверки пройдены")


if __name__ == "__main__":
    main()
