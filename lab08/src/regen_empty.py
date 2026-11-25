"""
ЛР8: точечная перегенерация ответов, оказавшихся пустыми.

Причина: выбранная модель — рассуждающая, и на части запросов она
исчерпывала бюджет токенов на reasoning, оставляя пустой видимый content
(finish_reason='length'). После увеличения бюджета в llm.llm_chat такие
ответы перегенерируются, а judge-оценка для них снимается заново.

Запуск: python regen_empty.py
Результат: обновлённые results/runs.jsonl и results/summary.json
"""
import json
import os

from evaluate import aggregate, judge_answer, score_answer
from prompt import build_context, map_sources
from rag import rag_answer
from retrieve import Retriever, load_corpus

BASE_DIR = os.path.dirname(__file__)
DATA_DIR = os.path.join(BASE_DIR, "..", "data")
RESULTS_DIR = os.path.join(BASE_DIR, "..", "results")
RUNS_PATH = os.path.join(RESULTS_DIR, "runs.jsonl")
SUMMARY_PATH = os.path.join(RESULTS_DIR, "summary.json")


def load_jsonl(path: str) -> list[dict]:
    with open(path, encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def main():
    questions = {q["id"]: q for q in load_jsonl(os.path.join(DATA_DIR, "questions.jsonl"))}
    runs = load_jsonl(RUNS_PATH)
    retriever = Retriever(load_corpus())

    targets = [(i, r) for i, r in enumerate(runs) if not r["answer"].strip()]
    print(f"Пустых ответов: {len(targets)}")

    for idx, run in targets:
        row = questions[run["id"]]
        result = rag_answer(row["question"], retriever, k=run["k"])
        sources = map_sources(result["retrieved"])
        auto = score_answer(result["answer"], sources, row["expected_facts"],
                            row["answerable"])
        judged = judge_answer(row["question"], result["answer"],
                              build_context(result["retrieved"])) if row["answerable"] else {}

        runs[idx] = {
            "id": run["id"],
            "type": run["type"],
            "answerable": run["answerable"],
            "k": run["k"],
            **result,
            "retrieval": run["retrieval"],
            "auto": auto,
            "judge": judged,
            "gold_doc_ids": run["gold_doc_ids"],
        }
        print(f"  {run['id']} k={run['k']}: {result['answer'][:80]!r}", flush=True)

    with open(RUNS_PATH, "w", encoding="utf-8") as f:
        for run in runs:
            f.write(json.dumps(run, ensure_ascii=False) + "\n")

    summaries = {f"k={k}": aggregate([r for r in runs if r["k"] == k])
                 for k in sorted({r["k"] for r in runs})}
    with open(SUMMARY_PATH, "w", encoding="utf-8") as f:
        json.dump(summaries, f, ensure_ascii=False, indent=2)
    print(json.dumps(summaries, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
