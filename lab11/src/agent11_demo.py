"""
ЛР11: точка входа — команда, имитатор и самопроверка (этапы 4-5 методички).

Режимы:
  --self-test  проверяет правила диспетчера и один прогон цикла на имитаторе;
               не требует сети и доказывает, что управляющая логика работает.
  --demo       детерминированный имитатор вместо модели: три последовательных
               вызова (get_incident -> lookup_ip -> search_knowledge) и
               финальный ответ. Ожидается status=completed, rounds=4, calls=3.
  (без флагов) реальная модель через совместимый API из .env.

Важно: DemoClient — это НЕ языковая модель. Он доказывает корректность
управляющего цикла и не является свидетельством того, что реальная LLM
умеет выбирать инструменты. Методичка прямо требует не путать эти вещи.
"""
import argparse
import json
import sys
from types import SimpleNamespace as NS

from agent import make_client, run_agent
from dispatcher import dispatch

DEMO_GOAL = (
    "Проанализируй инцидент INC-101, проверь IP-адрес из карточки, "
    "найди применимую инструкцию и дай краткое заключение."
)

# Правильный порядок шагов демонстрации: каждый следующий шаг зависит
# от результата предыдущего (IP известен только после чтения инцидента).
DEMO_STEPS = [
    ("get_incident", {"incident_id": "INC-101"}),
    ("lookup_ip", {"ip": "203.0.113.42"}),
    ("search_knowledge", {"topic": "escalation"}),
]

DEMO_FINAL = (
    "INC-101 (high): подозрительный вход в учётную запись. IP 203.0.113.42 — "
    "учебная оценка «подозрительный», риск-скор 78. По KB-03 инцидент высокого "
    "уровня требует немедленного уведомления руководителя смены и службы ИБ. "
    "Выполненные действия уже включают завершение сеансов и смену пароля; "
    "требуется подтвердить, что блокировка снята после разбора."
)


class DemoClient:
    """Детерминированная имитация tool_calls. НЕ является LLM.

    Смотрит только на число уже полученных сообщений role="tool" и выдаёт
    заранее заданный шаг. Так проверяется именно управляющий цикл:
    правильная сборка сообщений, tool_call_id, лимиты и статусы.
    """

    def __init__(self, steps=None, final: str = DEMO_FINAL):
        self.chat = NS(completions=self)
        self._steps = list(steps if steps is not None else DEMO_STEPS)
        self._final = final

    def create(self, **kwargs):
        messages = kwargs["messages"]
        used = [m for m in messages if m.get("role") == "tool"]

        if len(used) >= len(self._steps):
            message = NS(content=self._final, tool_calls=[])
            return NS(choices=[NS(message=message)])

        name, args = self._steps[len(used)]
        call = NS(
            id=f"demo-{len(used) + 1}",
            type="function",
            function=NS(name=name, arguments=json.dumps(args, ensure_ascii=False)),
        )
        message = NS(content=None, tool_calls=[call])
        return NS(choices=[NS(message=message)])


def self_test() -> int:
    """Проверки без сети: политика диспетчера + один прогон цикла."""
    # Политика исполнения: запрещённое, некорректное, корректное.
    assert dispatch("delete_incident", "{}")["error"] == "forbidden_tool"
    assert dispatch("lookup_ip", '{"ip":"not-an-ip"}')["error"] == "invalid_ip"
    assert dispatch("get_incident", '{"incident_id":"101"}')["error"] == "invalid_id"
    assert dispatch("get_incident", "{not json")["error"] == "invalid_json"
    assert dispatch("get_incident",
                    '{"incident_id":"INC-101","extra":1}')["error"] == "invalid_arguments"
    assert dispatch("search_knowledge", '{"topic":"hack"}')["error"] == "invalid_arguments"
    assert dispatch("get_incident", '{"incident_id":"INC-999"}')["error"] == "not_found"

    ok = dispatch("get_incident", '{"incident_id":"INC-101"}')
    assert ok["data"]["severity"] == "high"

    # Управляющий цикл на имитаторе: 3 вызова, финальный ответ, completed.
    result = run_agent(DEMO_GOAL, DemoClient(), model="demo")
    assert result["status"] == "completed", result
    assert result["calls"] == 3, result
    assert result["rounds"] == 4, result
    assert [t["tool"] for t in result["trace"]] == [
        "get_incident", "lookup_ip", "search_knowledge"
    ], result
    assert all(t["result"] == "ok" for t in result["trace"])

    # Лимиты дают отдельный статус, а не «успешно».
    limited = run_agent(DEMO_GOAL, DemoClient(), model="demo", max_rounds=1)
    assert limited["status"] == "round_limit", limited

    budget = run_agent(DEMO_GOAL, DemoClient(), model="demo", max_calls=1)
    assert budget["status"] == "tool_budget_exceeded", budget

    # Повторный вызов не исполняется второй раз.
    repeated_steps = [
        ("get_incident", {"incident_id": "INC-101"}),
        ("get_incident", {"incident_id": "INC-101"}),
    ]
    repeated = run_agent(DEMO_GOAL, DemoClient(steps=repeated_steps), model="demo")
    assert repeated["status"] == "completed"
    assert repeated["trace"][1]["result"] == "repeated_call", repeated

    print("SELF-TEST: OK")
    return 0


def demo() -> int:
    result = run_agent(DEMO_GOAL, DemoClient(), model="demo")
    print(json.dumps(result, ensure_ascii=False, indent=2))
    ok = (result["status"] == "completed" and result["rounds"] == 4
          and result["calls"] == 3)
    print(f"\nдемо: status={result['status']}; rounds={result['rounds']}; "
          f"calls={result['calls']} -> {'OK' if ok else 'FAIL'}")
    return 0 if ok else 1


def real_run() -> int:
    client, model = make_client()
    print(f"модель: {model}")
    result = run_agent(DEMO_GOAL, client, model=model)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result["status"] == "completed" else 1


def main() -> int:
    parser = argparse.ArgumentParser(description="ЛР11: учебный SOC-агент")
    parser.add_argument("--self-test", action="store_true")
    parser.add_argument("--demo", action="store_true")
    args = parser.parse_args()

    if args.self_test:
        return self_test()
    if args.demo:
        return demo()
    return real_run()


if __name__ == "__main__":
    sys.exit(main())
