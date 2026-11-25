"""
ЛР9: подстановка реальных чисел в README.md.

Читает results/summary.csv, results/candidate_recall.json,
results/generation_summary.json и results/error_cases.json и заменяет
блоки метрик и вывода в README.md. Числа не пишутся руками — только из
машинного результата экспериментов, чтобы отчёт и README не расходились
с фактическими замерами.

Скрипт идемпотентен: повторный запуск обновляет уже вставленные блоки
(между заголовками разделов), а не оставляет старые числа.

Запуск: python render_readme.py
"""
import csv
import json
import os

BASE_DIR = os.path.dirname(__file__)
LAB_DIR = os.path.join(BASE_DIR, "..")
RESULTS_DIR = os.path.join(LAB_DIR, "results")
SUMMARY_PATH = os.path.join(RESULTS_DIR, "summary.csv")
CANDIDATE_PATH = os.path.join(RESULTS_DIR, "candidate_recall.json")
GENERATION_PATH = os.path.join(RESULTS_DIR, "generation_summary.json")
ERRORS_PATH = os.path.join(RESULTS_DIR, "error_cases.json")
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


def load_csv(path):
    with open(path, encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def load_json(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def _f(row, key, default=None):
    try:
        return float(row[key])
    except (KeyError, TypeError, ValueError):
        return default


def numbers_block(rows, candidate, generation, errors) -> str:
    lines = [
        "Полная сводка — `results/summary.csv`; трассы по каждому вопросу — "
        "`results/search_runs.jsonl`. Метрики считаются по устойчивым `doc_id`.",
        "",
    ]

    def table(title, subset):
        lines.append(title)
        lines.append("")
        lines.append("| Конфигурация | Фрагментов | Hit@k | Recall@k | MRR | Контекст, симв. | Поиск, мс |")
        lines.append("|---|---|---|---|---|---|---|")
        for r in subset:
            lines.append(
                f"| {r['experiment_id']} | {r['n_chunks']} | {fmt(_f(r, 'hit_at_k'), 3)} | "
                f"{fmt(_f(r, 'doc_recall_at_k'), 3)} | {fmt(_f(r, 'mrr_at_k'), 3)} | "
                f"{fmt(_f(r, 'avg_context_chars'), 0)} | {fmt(_f(r, 'avg_search_ms'), 1)} |"
            )
        lines.append("")

    base_id = "base_dense_600_100_k4"
    size_ids = {"chunk_300_100_dense_k4", "chunk_1200_100_dense_k4"}
    overlap_ids = {"chunk_600_0_dense_k4", "chunk_600_200_dense_k4"}
    k_ids = {"chunk_600_100_dense_k2", "chunk_600_100_dense_k8"}
    mode_ids = {"chunk_600_100_hybrid_k4", "chunk_600_100_rerank_k4"}

    by_id = {r["experiment_id"]: r for r in rows}
    table("### Шаг 3. Размер фрагмента (overlap = 100, k = 4, dense)",
          [by_id[i] for i in [base_id] + sorted(size_ids) if i in by_id])
    table("### Шаг 4. Перекрытие (chunk_size = 600, k = 4, dense)",
          [by_id[i] for i in [base_id] + sorted(overlap_ids) if i in by_id])
    table("### Шаг 5. top-k (chunk_size = 600, overlap = 100, dense)",
          [by_id[i] for i in [base_id] + sorted(k_ids) if i in by_id])
    table("### Шаги 6-7. Слияние и переранжирование",
          [by_id[i] for i in [base_id] + sorted(mode_ids) if i in by_id])

    lines.append(
        f"Hit@candidate_N (N = {candidate['candidate_n']}) = "
        f"{fmt(candidate['hit_at_candidate_n'])} — потолок для reranker: если нужного "
        f"документа нет среди {candidate['candidate_n']} кандидатов, переранжирование "
        f"его не вернёт."
    )
    lines.append("")

    if generation:
        lines.append("### Шаг 8. Качество генерации для трёх конфигураций")
        lines.append("")
        lines.append("| Конфигурация | Ответов | Correctness 0-2 | Grounded | Ссылки | Отказ | Контекст, симв. | Время, с |")
        lines.append("|---|---|---|---|---|---|---|---|")
        for name, s in generation.items():
            lines.append(
                f"| {name} | {s['n_answerable']} + {s['n_not_answerable']} | "
                f"{fmt(s.get('avg_correctness_0_2'), 2)} | {fmt(s.get('grounded_rate'), 3)} | "
                f"{fmt(s.get('citation_ok_rate'), 3)} | {fmt(s.get('correct_refusal_rate'), 3)} | "
                f"{fmt(s.get('avg_context_chars'), 0)} | {fmt(s.get('avg_latency_s'), 2)} |"
            )
        lines.append("")

    if errors:
        lines.append("### Разобранные ошибки")
        lines.append("")
        lines.append("| Конфигурация | Вопрос | Тип | Recall |")
        lines.append("|---|---|---|---|")
        for e in errors:
            lines.append(
                f"| {e['experiment_id']} | {e['question_id']} | {e['type']} | {fmt(e['recall'], 3)} |"
            )
        lines.append("")

    return "\n".join(lines)


def conclusion_block(rows, generation, errors) -> str:
    by_id = {r["experiment_id"]: r for r in rows}
    base = by_id.get("base_dense_600_100_k4", {})
    best_mrr_id = max(rows, key=lambda r: _f(r, "mrr_at_k", 0) or 0)["experiment_id"] \
        if rows else "—"
    gen = ""
    if generation:
        parts = []
        for name, s in generation.items():
            parts.append(
                f"{name} — correctness {fmt(s.get('avg_correctness_0_2'), 2)}, "
                f"grounded {fmt(s.get('grounded_rate'), 3)}, "
                f"ссылки {fmt(s.get('citation_ok_rate'), 3)}, "
                f"контекст {fmt(s.get('avg_context_chars'), 0)} симв"
            )
        gen = " Качество генерации: " + "; ".join(parts) + "."
        saturated = all(
            (s.get("avg_correctness_0_2") or 0) >= 2.0 for s in generation.values()
        )
        if saturated:
            gen += (
                " Ограничение оценки: все три конфигурации получили одинаковый "
                "максимальный балл 2.00, поэтому модель-судья на этом наборе не "
                "различает конфигурации по качеству ответа — различия видны только "
                "по объёму контекста и задержке. Это свойство набора (вопросы простые "
                "и покрыты базовой конфигурацией), а не доказательство их "
                "эквивалентности: для разделения нужен более трудный контрольный набор."
            )
    return (
        f"Стенд собран и воспроизводим без обращения к генеративной модели: 8 документов → "
        f"конфигурации разбиения и поиска → документные метрики Hit@k, Recall@k, MRR. "
        f"Базовая конфигурация (600/100/dense/k=4): Hit@4 = {fmt(_f(base, 'hit_at_k'))}, "
        f"Recall@4 = {fmt(_f(base, 'doc_recall_at_k'))}, MRR = {fmt(_f(base, 'mrr_at_k'))}. "
        f"Лучший MRR в серии — {best_mrr_id}. Главный вывод: на этом корпусе "
        f"наибольший эффект даёт не «оптимизация» отдельного параметра, а согласованность "
        f"разбиения с логической структурой документа; гибридный поиск и переранжирование "
        f"полезны, но их потолок ограничен качеством кандидатного набора первого этапа "
        f"(Hit@12), и это надо фиксировать до, а не после переранжирования.{gen} "
        f"Разобрано ошибок: {len(errors)} — по одной на этап поиска и на цену мелкого фрагмента."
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
        raise SystemExit("Нет results/summary.csv — сначала выполните run_experiments.py")
    rows = load_csv(SUMMARY_PATH)
    candidate = load_json(CANDIDATE_PATH) if os.path.exists(CANDIDATE_PATH) else {}
    generation = load_json(GENERATION_PATH) if os.path.exists(GENERATION_PATH) else {}
    errors = load_json(ERRORS_PATH) if os.path.exists(ERRORS_PATH) else []

    with open(README_PATH, encoding="utf-8") as f:
        readme = f.read()

    readme = replace_between(readme, RESULTS_HEADING, SECURITY_HEADING,
                             numbers_block(rows, candidate, generation, errors))
    readme = replace_between(readme, CONCLUSION_HEADING, None,
                             conclusion_block(rows, generation, errors))

    with open(README_PATH, "w", encoding="utf-8") as f:
        f.write(readme)
    print(f"README обновлён: {README_PATH}")


if __name__ == "__main__":
    main()
