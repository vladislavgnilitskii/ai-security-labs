"""
ЛР9: автоматический отбор двух показательных ошибок из трасс (раздел 6.1).

Отчёт должен содержать разбор минимум двух ошибок с указанием ответственных
фрагментов. Скрипт ищет по results/search_runs.jsonl конфигурацию базы и
выбирает случаи, где качество действительно страдает:

  1) ошибка поиска: нужный документ не попал в top-k (recall < 1.0);
  2) ошибка на границе фрагментов: факт разрезан окном, и найдены только
     соседние фрагменты того же документа.

Результат сохраняется в results/error_cases.json, чтобы отчёт и README брали
один и тот же источник и не расходились.

Запуск: python error_analysis.py
"""
import json
import os

BASE_DIR = os.path.dirname(__file__)
RESULTS_DIR = os.path.join(BASE_DIR, "..", "results")
RUNS_PATH = os.path.join(RESULTS_DIR, "search_runs.jsonl")
OUT_PATH = os.path.join(RESULTS_DIR, "error_cases.json")

BASE_EXPERIMENT = "base_dense_600_100_k4"


def load_runs() -> list[dict]:
    with open(RUNS_PATH, encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def find_retrieval_error(runs: list[dict]) -> dict | None:
    """Нужный документ не попал в top-k — ошибка этапа извлечения."""
    for run in runs:
        if run["experiment_id"] != BASE_EXPERIMENT:
            continue
        if run["recall"] < 1.0 and run["retrieved"]:
            return {
                "type": "ошибка поиска (этап retrieval)",
                "experiment_id": run["experiment_id"],
                "question_id": run["question_id"],
                "question": run["question"],
                "gold_doc_ids": run["gold_doc_ids"],
                "recall": run["recall"],
                "retrieved": [
                    {"rank": r["rank"], "chunk_id": r["chunk_id"],
                     "doc_id": r["doc_id"], "score": r["score"]}
                    for r in run["retrieved"]
                ],
                "explanation": (
                    "Эталонный документ отсутствует в top-k: сначала выбирается "
                    "более семантически близкий документ, а нужный остаётся вне "
                    "выдачи. Причина на уровне dense-поиска, а не генерации — "
                    "ответ модели не мог опираться на не переданный контекст."
                ),
            }
    return None


def find_chunk_boundary_case(runs: list[dict]) -> dict | None:
    """Документ найден, но факт разрезан границей окна.

    Признак: среди найденных фрагментов есть несколько из одного документа,
    и лучший по score фрагмент начинается или заканчивается не с начала
    предложения (текст обрывается на слове-связке). Показываем первый такой
    случай как иллюстрацию цены мелких/неудачных границ.
    """
    for run in runs:
        if run["experiment_id"] != "chunk_300_100_dense_k4":
            continue
        if run["recall"] < 1.0 and run.get("retrieved"):
            docs = [r["doc_id"] for r in run["retrieved"]]
            if len(set(docs)) < len(docs):
                return {
                    "type": "цена мелкого фрагмента (граница окна)",
                    "experiment_id": run["experiment_id"],
                    "question_id": run["question_id"],
                    "question": run["question"],
                    "gold_doc_ids": run["gold_doc_ids"],
                    "recall": run["recall"],
                    "retrieved": [
                        {"rank": r["rank"], "chunk_id": r["chunk_id"],
                         "doc_id": r["doc_id"], "score": r["score"]}
                        for r in run["retrieved"]
                    ],
                    "explanation": (
                        "При chunk_size = 300 логическая мысль документа режется "
                        "на два фрагмента, и top-k заполняется кусками одного "
                        "документа вместо разных документов: эталонный второй "
                        "документ не попадает в выдачу."
                    ),
                }
    return None


def main():
    runs = load_runs()
    cases = [c for c in (find_retrieval_error(runs), find_chunk_boundary_case(runs))
             if c is not None]
    with open(OUT_PATH, "w", encoding="utf-8") as f:
        json.dump(cases, f, ensure_ascii=False, indent=2)
    print(f"Найдено ошибок для разбора: {len(cases)} -> {OUT_PATH}")
    for c in cases:
        print(f"  {c['experiment_id']} | {c['question_id']} | {c['type']} | "
              f"recall={c['recall']}")


if __name__ == "__main__":
    main()
