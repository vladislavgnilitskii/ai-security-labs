"""
ЛР8: подготовка таблицы ручной экспертной оценки ответов (шаг 8 методички).

Скрипт берёт прогон при выбранном k из results/runs.jsonl и формирует
results/answer_review.csv с пустыми колонками для эксперта: корректность,
полнота, опора на контекст, цитирование, отказ (0-2 по каждой).

Эксперт заполняет их вручную — автооценка judge от модели остаётся
в summary.json отдельно и не подменяет экспертную разметку.
"""
import csv
import json
import os

BASE_DIR = os.path.dirname(__file__)
RESULTS_DIR = os.path.join(BASE_DIR, "..", "results")
RUNS_PATH = os.path.join(RESULTS_DIR, "runs.jsonl")
REVIEW_PATH = os.path.join(RESULTS_DIR, "answer_review.csv")

FIELDS = [
    "id", "type", "answerable", "question", "answer_short",
    "cited_sources", "citation_valid", "facts_coverage",
    "correctness_0_2", "completeness_0_2", "grounding_0_2",
    "citation_0_2", "refusal_0_2", "comment",
]


def main():
    k = 4
    rows = []
    with open(RUNS_PATH, encoding="utf-8") as f:
        for line in f:
            if not line.strip():
                continue
            run = json.loads(line)
            if run["k"] != k:
                continue
            rows.append({
                "id": run["id"],
                "type": run["type"],
                "answerable": run["answerable"],
                "question": run["question"],
                "answer_short": run["answer"][:300].replace("\n", " "),
                "cited_sources": ",".join(run["cited_sources"]),
                "citation_valid": run["auto"]["citation_valid"],
                "facts_coverage": run["auto"]["facts_coverage"],
                "correctness_0_2": "",
                "completeness_0_2": "",
                "grounding_0_2": "",
                "citation_0_2": "",
                "refusal_0_2": "",
                "comment": "",
            })
    with open(REVIEW_PATH, "w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=FIELDS)
        writer.writeheader()
        writer.writerows(rows)
    print(f"Записано {len(rows)} строк для ручной оценки: {REVIEW_PATH}")


if __name__ == "__main__":
    main()
