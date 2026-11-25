"""
ЛР9: серия экспериментов с параметрами поиска (шаги 3-7 методички).

Каждая серия меняет ОДИН фактор относительно базовой конфигурации
(600 / 100 / dense / k=4):

  шаг 3  — размер фрагмента: 300, 600, 1200 (overlap=100, k=4);
  шаг 4  — перекрытие: 0, 100, 200 (size=600, k=4);
  шаг 5  — top-k: 2, 4, 8 (size=600, overlap=100);
  шаг 6  — гибридный поиск (dense + TF-IDF через RRF), 600/100/k=4;
  шаг 7  — переранжирование поверх candidate_N=12.

Метрики — документные (Hit@k, Recall@k, MRR по устойчивым doc_id), потому
что при смене chunk_size идентификаторы фрагментов меняются и сравнивать
их между конфигурациями некорректно (раздел 2.5 методички).

Результаты:
  results/summary.csv      — сводная таблица конфигураций;
  results/search_runs.jsonl — подробности по каждому вопросу и конфигурации;
  results/candidate_recall.json — Hit@12 (потолок для reranker).

Запуск: python run_experiments.py
"""
import csv
import json
import os
import sys
import time

import numpy as np
from sentence_transformers import SentenceTransformer

from search import (
    MODEL_NAME,
    build_index,
    candidate_recall,
    evaluate,
    load_documents,
    metrics_for_question,
    read_jsonl,
    retrieve,
)

BASE_DIR = os.path.dirname(__file__)
DATA_DIR = os.path.join(BASE_DIR, "..", "data")
RESULTS_DIR = os.path.join(BASE_DIR, "..", "results")

SUMMARY_PATH = os.path.join(RESULTS_DIR, "summary.csv")
RUNS_PATH = os.path.join(RESULTS_DIR, "search_runs.jsonl")
CANDIDATE_PATH = os.path.join(RESULTS_DIR, "candidate_recall.json")

BASE = {"size": 600, "overlap": 100, "k": 4, "mode": "dense"}


def experiment_matrix() -> list[dict]:
    """Полный список конфигураций: базовая линия + по одному фактору."""
    configs = [dict(BASE, experiment_id="base_dense_600_100_k4")]

    for size in (300, 1200):
        configs.append({
            "size": size, "overlap": 100, "k": 4, "mode": "dense",
            "experiment_id": f"chunk_{size}_100_dense_k4",
        })

    for overlap in (0, 200):
        configs.append({
            "size": 600, "overlap": overlap, "k": 4, "mode": "dense",
            "experiment_id": f"chunk_600_{overlap}_dense_k4",
        })

    for k in (2, 8):
        configs.append({
            "size": 600, "overlap": 100, "k": k, "mode": "dense",
            "experiment_id": f"chunk_600_100_dense_k{k}",
        })

    configs.append({
        "size": 600, "overlap": 100, "k": 4, "mode": "hybrid",
        "experiment_id": "chunk_600_100_hybrid_k4",
    })
    configs.append({
        "size": 600, "overlap": 100, "k": 4, "mode": "rerank",
        "experiment_id": "chunk_600_100_rerank_k4",
    })
    return configs


def run_config(model: SentenceTransformer, docs: list[dict],
               questions: list[dict], cfg: dict) -> dict:
    """Прогоняет одну конфигурацию и возвращает сводку метрик."""
    key = (cfg["size"], cfg["overlap"])
    index = build_index(docs, model, size=key[0], overlap=key[1])

    # Подробности по каждому вопросу сохраняем, чтобы отчёт мог разобрать
    # конкретные случаи без повторного запуска.
    per_question = []
    for q in questions:
        if not q["answerable"]:
            continue
        found = retrieve(index, q["question"], k=cfg["k"], mode=cfg["mode"])
        m = metrics_for_question(found, q["gold_doc_ids"])
        per_question.append({
            "experiment_id": cfg["experiment_id"],
            "question_id": q["id"],
            "question": q["question"],
            "gold_doc_ids": q["gold_doc_ids"],
            "retrieved": [
                {"rank": r["rank"], "chunk_id": r["chunk_id"],
                 "doc_id": r["doc_id"], "score": r["score"]}
                for r in found
            ],
            **m,
        })

    summary = evaluate(index, questions, k=cfg["k"], mode=cfg["mode"])
    summary.update({
        "experiment_id": cfg["experiment_id"],
        "n_chunks": len(index.chunks),
        "build_seconds": index.build_seconds,
        "embedding_model": MODEL_NAME,
    })
    # Средняя задержка поиска по конфигурации (только этап извлечения).
    t0 = time.perf_counter()
    for _ in range(3):
        for q in questions:
            if q["answerable"]:
                retrieve(index, q["question"], k=cfg["k"], mode=cfg["mode"])
    summary["avg_search_ms"] = round(
        (time.perf_counter() - t0) * 1000
        / (3 * sum(1 for q in questions if q["answerable"])), 2
    )
    return {"summary": summary, "per_question": per_question}


def main():
    os.makedirs(RESULTS_DIR, exist_ok=True)
    docs = load_documents(os.path.join(DATA_DIR, "documents"))
    questions = read_jsonl(os.path.join(DATA_DIR, "questions.jsonl"))
    model = SentenceTransformer(MODEL_NAME)

    configs = experiment_matrix()
    rows = []
    with open(RUNS_PATH, "w", encoding="utf-8") as f_runs:
        for cfg in configs:
            cut_seed = sum(ord(c) for c in cfg["experiment_id"]) % 1000
            np.random.seed(cut_seed)  # фиксируем, если где-то есть случайность
            print(f"\n=== {cfg['experiment_id']} ===", flush=True)
            result = run_config(model, docs, questions, cfg)
            summary = result["summary"]
            summary["seed"] = cut_seed
            summary["timestamp"] = time.strftime("%Y-%m-%dT%H:%M:%S")
            rows.append(summary)
            for run in result["per_question"]:
                f_runs.write(json.dumps(run, ensure_ascii=False) + "\n")
            print(json.dumps({k: summary[k] for k in (
                "experiment_id", "n_chunks", "hit_at_k", "doc_recall_at_k",
                "mrr_at_k", "avg_context_chars", "avg_search_ms",
            )}, ensure_ascii=False, indent=2), flush=True)

    # Hit@12 — потолок качества для reranker (шаг 7 методички).
    base_index = build_index(docs, model, BASE["size"], BASE["overlap"])
    cand = candidate_recall(base_index, questions, candidate_n=12)
    with open(CANDIDATE_PATH, "w", encoding="utf-8") as f:
        json.dump(cand, f, ensure_ascii=False, indent=2)

    fields = list(rows[0].keys())
    with open(SUMMARY_PATH, "w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)

    print(f"\nСводка: {SUMMARY_PATH}")
    print(f"Трассы: {RUNS_PATH}")
    print(f"Hit@12: {cand}")


if __name__ == "__main__":
    main()
