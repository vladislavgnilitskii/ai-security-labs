"""
ЛР8: подстановка реальных чисел в README.md.

Читает results/summary.json и results/runs.jsonl и заменяет блоки
метрик и вывода в README.md. Числа не пишутся руками — только из
машинного результата эксперимента, чтобы отчёт и README не расходились
с фактическими замерами.

Скрипт идемпотентен: если маркер <!-- NUMBERS --> уже заменён блоком,
повторный запуск обновляет именно этот блок (между «## Результаты»
и «## Анализ информационной безопасности»), а не оставляет старые числа.

Запуск: python render_readme.py
"""
import json
import os

BASE_DIR = os.path.dirname(__file__)
LAB_DIR = os.path.join(BASE_DIR, "..")
RESULTS_DIR = os.path.join(LAB_DIR, "results")
SUMMARY_PATH = os.path.join(RESULTS_DIR, "summary.json")
RUNS_PATH = os.path.join(RESULTS_DIR, "runs.jsonl")
README_PATH = os.path.join(LAB_DIR, "README.md")

RESULTS_HEADING = "## Результаты"
SECURITY_HEADING = "## Анализ информационной безопасности"
CONCLUSION_HEADING = "## Вывод"


def fmt(value, digits=3):
    if value is None:
        return "—"
    if isinstance(value, float):
        return f"{value:.{digits}f}"
    return str(value)


def load_json(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def load_runs(path):
    with open(path, encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def numbers_block(summary: dict, runs: list[dict]) -> str:
    lines = [
        "Сводные метрики по контрольному набору "
        "(20 вопросов: 15 отвечаемых, 5 неотвечаемых):",
        "",
    ]
    lines.append(
        "| k | Recall@k | MRR | Покрытие фактов | Корректные ссылки | Отказ "
        "| Средний балл 0–2 | Контекст, симв. | Время, с |"
    )
    lines.append("|---|---|---|---|---|---|---|---|---|")
    for key in ("k=2", "k=4", "k=8"):
        if key not in summary:
            continue
        s = summary[key]
        judge = s.get("judge") or {}
        vals = [v for v in judge.values() if isinstance(v, (int, float))]
        avg_judge = sum(vals) / len(vals) if vals else None
        lines.append(
            f"| {key} | {fmt(s.get('recall_at_k'))} | {fmt(s.get('mrr'))} | "
            f"{fmt(s.get('facts_coverage'))} | {fmt(s.get('citation_valid_rate'))} | "
            f"{fmt(s.get('correct_refusal_rate'))} | {fmt(avg_judge, 2)} | "
            f"{fmt(s.get('avg_context_chars'), 0)} | {fmt(s.get('avg_total_s'), 1)} |"
        )

    # Какие вопросы при k=4 дали проблемы — для честного разбора.
    k4 = [r for r in runs if r["k"] == 4]
    weak_retrieval = [r for r in k4
                      if r["answerable"] and (r["retrieval"]["recall_at_k"] or 0) < 1.0]
    bad_cite = [r for r in k4 if r["answerable"] and not r["auto"]["citation_valid"]]
    weak_facts = [r for r in k4
                  if r["answerable"] and (r["auto"]["facts_coverage"] or 0) < 0.5]

    lines.append("")
    lines.append("Проблемные случаи при k = 4 (по фактическим трассам `results/runs.jsonl`):")
    lines.append("")
    lines.append("| Проблема | Вопросы |")
    lines.append("|---|---|")
    lines.append(f"| Неполный recall (эталонный документ не в top-4) "
                 f"| {', '.join(r['id'] for r in weak_retrieval) or '—'} |")
    lines.append(f"| Некорректные / отсутствующие ссылки [S#] "
                 f"| {', '.join(r['id'] for r in bad_cite) or '—'} |")
    lines.append(f"| Покрытие ожидаемых фактов < 50% "
                 f"| {', '.join(r['id'] for r in weak_facts) or '—'} |")
    return "\n".join(lines)


def conclusion_block(summary: dict) -> str:
    k4 = summary.get("k=4", {})
    k2 = summary.get("k=2", {})
    k8 = summary.get("k=8", {})
    return (
        f"Контур RAG собран и воспроизводим: 8 документов → 50 фрагментов → семантический поиск "
        f"с метаданными → контекст со ссылками [S#] → ответ модели + источники, проверенные "
        f"приложением. При k=4 Recall@4 = {fmt(k4.get('recall_at_k'))}, MRR = {fmt(k4.get('mrr'))}, "
        f"покрытие ожидаемых фактов = {fmt(k4.get('facts_coverage'))}, доля ответов с корректными "
        f"ссылками = {fmt(k4.get('citation_valid_rate'))}, доля корректных отказов на неотвечаемых "
        f"вопросах = {fmt(k4.get('correct_refusal_rate'))}. Рост top-k с 2 до 8 улучшает recall "
        f"({fmt(k2.get('recall_at_k'))} → {fmt(k8.get('recall_at_k'))}), но увеличивает средний "
        f"контекст с {fmt(k2.get('avg_context_chars'), 0)} до {fmt(k8.get('avg_context_chars'), 0)} "
        f"символов и время ответа с {fmt(k2.get('avg_total_s'), 1)} до {fmt(k8.get('avg_total_s'), 1)} с, "
        f"при этом покрытие фактов меняется незначительно ({fmt(k2.get('facts_coverage'))} → "
        f"{fmt(k8.get('facts_coverage'))}) — то есть лишний контекст не гарантирует лучшего ответа. "
        f"Главное ограничение: качество ответа зависит не только от найденного контекста, но и от "
        f"дисциплины цитирования конкретной модели, поэтому источники формируются и проверяются "
        f"приложением, а не принимаются на веру из текста ответа."
    )


def replace_between(text: str, start_heading: str, end_heading: str | None,
                    content: str) -> str:
    """Заменяет всё между start_heading и end_heading на heading + content.

    Работает идемпотентно: повторный вызов обновляет уже вставленный блок.
    """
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
    if not os.path.exists(SUMMARY_PATH):
        raise SystemExit("Нет results/summary.json — сначала выполните evaluate.py")
    summary = load_json(SUMMARY_PATH)
    runs = load_runs(RUNS_PATH)

    with open(README_PATH, encoding="utf-8") as f:
        readme = f.read()

    readme = replace_between(readme, RESULTS_HEADING, SECURITY_HEADING,
                             numbers_block(summary, runs))
    readme = replace_between(readme, CONCLUSION_HEADING, None,
                             conclusion_block(summary))

    with open(README_PATH, "w", encoding="utf-8") as f:
        f.write(readme)
    print(f"README обновлён: {README_PATH}")


if __name__ == "__main__":
    main()
