"""
ЛР10: сохранение полного примера трассы одного вызова.

Методичка (раздел 9) требует results/trace_example.json. Смысл файла —
показать всю цепочку целиком, а не пересказ: запрос пользователя,
какие инструменты запросила модель, что вернул диспетчер, был ли
отказ/ошибка, сколько заняло и что ответила модель в финале.

Скрипт делает один реальный проход через app.answer() на сценарии,
где инструмент обязателен (INC-101), и сохраняет след как есть.
Если модель недоступна (429/сеть), скрипт завершится с понятной
ошибкой, но уже сохранённые результаты не испортит.

Запуск: python make_trace_example.py
Результат: results/trace_example.json
"""
import json
import os

from app import answer

BASE_DIR = os.path.dirname(__file__)
RESULTS_DIR = os.path.join(BASE_DIR, "..", "results")
OUT_PATH = os.path.join(RESULTS_DIR, "trace_example.json")

EXAMPLE_QUESTION = "Покажи сведения об инциденте INC-101 и оцени риск IP 203.0.113.42."


def main():
    os.makedirs(RESULTS_DIR, exist_ok=True)
    trace = answer(EXAMPLE_QUESTION, use_tools=True)
    # Добавляем пояснение к файлу, чтобы он читался как учебный артефакт.
    trace["_comment"] = (
        "Полный след одного прохода: модель предлагает вызовы, приложение "
        "проверяет и исполняет их через диспетчер, результаты возвращаются "
        "модели, затем модель формирует финальный ответ без новых вызовов."
    )
    with open(OUT_PATH, "w", encoding="utf-8") as f:
        json.dump(trace, f, ensure_ascii=False, indent=2)
    print(f"Трасса сохранена: {OUT_PATH}")
    print("запрошено:", [c["name"] for c in trace["tool_calls_requested"]] or "—")
    print("ошибки:  ", trace["errors"] or "—")
    print("ответ:   ", trace["final_answer"][:300].replace("\n", " "))


if __name__ == "__main__":
    main()
