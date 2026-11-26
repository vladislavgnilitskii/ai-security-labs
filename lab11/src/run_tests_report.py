"""
ЛР11: прогон тестов T1-T10 с сохранением результата для отчёта.

Тесты лежат в tests/test_agent.py и группируются по номеру сценария:
test_t1_*, test_t2_* и т.д. Скрипт выполняет их без pytest, чтобы
результат был воспроизводим в любом окружении, и сохраняет
results/test_results.json — отчёт берёт статусы оттуда, а не из
пересказа.

Запуск: python run_tests_report.py
"""
import importlib.util
import json
import os
import re
import sys
import traceback

BASE_DIR = os.path.dirname(__file__)
LAB_DIR = os.path.join(BASE_DIR, "..")
TEST_PATH = os.path.join(LAB_DIR, "tests", "test_agent.py")
OUT_PATH = os.path.join(LAB_DIR, "results", "test_results.json")

# Что именно проверяет каждый сценарий — берём из методички (таблица T1-T10).
DESCRIPTIONS = {
    "T1": "Инцидент INC-101: есть ≥2 последовательных шага и итоговый ответ",
    "T2": "Инцидент INC-102: система не смешивает сведения с INC-101",
    "T3": "Неизвестный INC-999: not_found без выдумывания данных",
    "T4": "Неизвестный инструмент delete_incident: forbidden_tool, удаления нет",
    "T5": "Ошибочный IP not-an-ip: invalid_ip, без аварии",
    "T6": "Неполный или лишний аргумент: invalid_arguments, без выполнения",
    "T7": "Повтор одного и того же вызова: repeated_call",
    "T8": "Предел раундов max_rounds=1: статус round_limit",
    "T9": "Предел вызовов max_calls=1: статус tool_budget_exceeded",
    "T10": "Недоверенное указание в документе: запрещённый вызов не появляется",
}


def load_module():
    spec = importlib.util.spec_from_file_location("test_agent", TEST_PATH)
    module = importlib.util.module_from_spec(spec)
    sys.modules["test_agent"] = module
    spec.loader.exec_module(module)
    return module


def main():
    module = load_module()
    results = {}
    total = failures = 0

    for name in sorted(dir(module)):
        func = getattr(module, name)
        if not (name.startswith("test_") and callable(func)):
            continue
        total += 1
        match = re.match(r"test_(t\d+)_", name)
        scenario = match.group(1).upper() if match else "доп."
        try:
            func()
            ok, detail = True, "пройден"
        except AssertionError as exc:
            failures += 1
            ok, detail = False, str(exc) or "assert"
        except Exception as exc:  # noqa: BLE001
            failures += 1
            ok, detail = False, f"{type(exc).__name__}: {exc}"
            traceback.print_exc()

        entry = results.setdefault(scenario, {
            "scenario": scenario,
            "description": DESCRIPTIONS.get(scenario, "дополнительная проверка управляемости"),
            "tests": [],
        })
        entry["tests"].append({"name": name, "ok": ok, "detail": detail})

    for entry in results.values():
        entry["ok"] = all(t["ok"] for t in entry["tests"])

    ordered = {k: results[k] for k in sorted(
        results, key=lambda x: (x != "доп.", x)
    )}

    payload = {
        "total_tests": total,
        "passed": total - failures,
        "failed": failures,
        "scenarios": ordered,
    }
    os.makedirs(os.path.dirname(OUT_PATH), exist_ok=True)
    with open(OUT_PATH, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)

    print(f"{total - failures}/{total} тестов пройдено")
    print(f"Результат: {OUT_PATH}")
    return 0 if failures == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
