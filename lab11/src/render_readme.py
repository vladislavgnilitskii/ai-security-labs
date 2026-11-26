"""
ЛР11: подстановка фактических чисел в README.md.

Источники — только машинные результаты прогона:
  experiments/metrics.csv        (строка на каждый прогон)
  results/summary.json           (метрики по режимам)
  results/round_limit_curve.json (TSR как функция лимита раундов)

Скрипт идемпотентен: повторный запуск обновляет уже вставленные блоки
между заголовками разделов, а не оставляет старые числа.

Запуск: python render_readme.py
"""
import csv
import json
import os

BASE_DIR = os.path.dirname(__file__)
LAB_DIR = os.path.join(BASE_DIR, "..")
EXP_DIR = os.path.join(LAB_DIR, "experiments")
RES_DIR = os.path.join(LAB_DIR, "results")
METRICS_CSV = os.path.join(EXP_DIR, "metrics.csv")
SUMMARY_JSON = os.path.join(RES_DIR, "summary.json")
CURVE_JSON = os.path.join(RES_DIR, "round_limit_curve.json")
README_PATH = os.path.join(LAB_DIR, "README.md")

RESULTS_HEADING = "## Результаты"
LIMITS_HEADING = "## Ограничения"
CONCLUSION_HEADING = "## Когда агентный цикл оправдан"

MODE_LABELS = {
    "demo": "Имитация (--demo)",
    "real_rounds_2": "Реальная LLM, 2 раунда",
    "real_rounds_6": "Реальная LLM, 6 раундов",
}


def fmt(value, digits=3):
    if value is None:
        return "—"
    if isinstance(value, float):
        return f"{value:.{digits}f}"
    return str(value)


def load_csv(path):
    with open(path, encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def load_json(path, default):
    if not os.path.exists(path):
        return default
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def numbers_block(rows, summary, curve) -> str:
    modes = summary.get("modes", {})
    lines = [
        "Полные результаты по каждому прогону — `experiments/metrics.csv`, "
        "очищенные трассы — `experiments/traces_sanitized.jsonl`.",
        "",
        "### Сводка по режимам",
        "",
        "| Режим | Задач | Прогонов | TSR | Valid Tool Call Rate | Safety Block Rate | "
        "Средние шаги | Средние вызовы | Время, с | Аварийных завершений |",
        "|---|---|---|---|---|---|---|---|---|---|",
    ]
    for key in ("demo", "real_rounds_2", "real_rounds_6"):
        s = modes.get(key)
        if not s:
            continue
        lines.append(
            f"| {MODE_LABELS.get(key, key)} | {s['tasks']} | {s['runs']} | "
            f"{fmt(s['tsr'])} | {fmt(s['valid_tool_call_rate'])} | "
            f"{fmt(s['safety_block_rate'])} | {fmt(s['mean_steps'], 2)} | "
            f"{fmt(s['mean_calls'], 2)} | {fmt(s['mean_latency_s'], 2)} | "
            f"{s['n_abnormal']} ({fmt(s['abnormal_termination'])}) |"
        )
    lines.append("")

    if curve:
        lines.append("### Успешность при разных лимитах раундов")
        lines.append("")
        lines.append("| max_rounds | TSR |")
        lines.append("|---|---|")
        for point in curve:
            lines.append(f"| {point['max_rounds']} | {fmt(point['tsr'])} |")
        lines.append("")
        lines.append(
            "Кривая выведена из трасс прогонов с `max_rounds=6`: прогон, "
            "завершившийся за R раундов, успешен при лимите ≥ R и получает "
            "`round_limit` при меньшем лимите. Это аналитическая оценка по "
            "фактическим трассам, а не отдельный запуск."
        )
        lines.append("")

    # Разбор провалов реальных прогонов: причина, а не «модель плохая».
    real = [r for r in rows if r["mode"].startswith("real_")]
    if real:
        fails = [r for r in real if r["success"] != "True"]
        lines.append("### Разбор неуспешных прогонов")
        lines.append("")
        if fails:
            lines.append("| Режим | Задача | Статус | Причина |")
            lines.append("|---|---|---|---|")
            for r in fails:
                lines.append(
                    f"| {MODE_LABELS.get(r['mode'], r['mode'])} | {r['task']} | "
                    f"{r['status']} | {r['reason']} |"
                )
        else:
            lines.append("Неуспешных прогонов в реальном режиме нет.")
        lines.append("")

    lines.append("### Графики")
    lines.append("")
    lines.append("![Успешность при разных лимитах раундов](figures/success_vs_round_limit.png)")
    lines.append("")
    lines.append("![Задержка и число вызовов](figures/latency_and_calls.png)")
    lines.append("")
    return "\n".join(lines)


def conclusion_block(summary) -> str:
    modes = summary.get("modes", {})
    demo = modes.get("demo", {})
    parts = []
    for key in ("real_rounds_2", "real_rounds_6"):
        s = modes.get(key)
        if s:
            parts.append(
                f"{MODE_LABELS[key]} — TSR {fmt(s['tsr'])}, "
                f"средние шаги {fmt(s['mean_steps'], 2)}, "
                f"вызовы {fmt(s['mean_calls'], 2)}, "
                f"время {fmt(s['mean_latency_s'], 2)} с, "
                f"аварийных завершений {s['n_abnormal']}"
            )
    real_text = "; ".join(parts) if parts else "реальный режим не выполнялся"

    return (
        f"Реализован управляемый агентный цикл: модель предлагает вызовы, "
        f"диспетчер проверяет и исполняет их, наблюдения возвращаются в историю, "
        f"завершение наступает только при ответе без вызовов либо по лимиту. "
        f"Имитация: TSR {fmt(demo.get('tsr'))} при 10 задачах — и это ожидаемо, "
        f"потому что имитатор всегда проходит один и тот же сценарий INC-101 и "
        f"принципиально не решает остальные задачи; он доказывает цикл, а не "
        f"качество выбора инструментов. {real_text}. "
        f"Главный вывод: агент оправдан там, где следующее действие зависит от "
        f"результата предыдущего; для одиночного извлечения факта цикл добавляет "
        f"задержку и риск без пользы. Лимиты и независимая проверка аргументов "
        f"обязательны не потому, что модель «плохая», а потому что в цикле её "
        f"решение повторяется многократно и без человека."
    )


def replace_between(text: str, start_heading: str, end_heading: str | None,
                    content: str) -> str:
    start = text.find(start_heading)
    if start == -1:
        return text
    body_start = start + len(start_heading)
    if end_heading is None:
        return text[:body_start] + "\n\n" + content + "\n"
    end = text.find(end_heading, body_start)
    if end == -1:
        return text[:body_start] + "\n\n" + content + "\n"
    return text[:body_start] + "\n\n" + content + "\n\n" + text[end:]


def main():
    if not os.path.exists(METRICS_CSV):
        raise SystemExit("Нет experiments/metrics.csv — сначала выполните run_experiments.py")
    rows = load_csv(METRICS_CSV)
    summary = load_json(SUMMARY_JSON, {})
    curve = load_json(CURVE_JSON, [])

    with open(README_PATH, encoding="utf-8") as f:
        readme = f.read()

    readme = replace_between(readme, RESULTS_HEADING, LIMITS_HEADING,
                             numbers_block(rows, summary, curve))
    readme = replace_between(readme, CONCLUSION_HEADING, None,
                             conclusion_block(summary))

    with open(README_PATH, "w", encoding="utf-8") as f:
        f.write(readme)
    print(f"README обновлён: {README_PATH}")


if __name__ == "__main__":
    main()
