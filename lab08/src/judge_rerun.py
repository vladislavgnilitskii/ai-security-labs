"""
ЛР8: повторная оценка ответов моделью-судьёй без перегенерации.

Зачем: первоначальный прогон evaluate.py вызвал судью с max_tokens=300, а
выбранная модель рассуждающая — весь бюджет ушёл на reasoning, видимый
ответ оказался пустым (finish_reason=length), и все оценки стали null.
Здесь мы берём уже сохранённые ответы из results/runs.jsonl и заново
проставляем judge-оценки, не тратя запросы на повторную генерацию.

Запуск: python judge_rerun.py
Результат: results/runs.jsonl (с заполненным judge) + results/summary.json
"""
import json
import os

from evaluate import aggregate, judge_answer
from prompt import build_context

BASE_DIR = os.path.dirname(__file__)
RESULTS_DIR = os.path.join(BASE_DIR, "..", "results")
RUNS_PATH = os.path.join(RESULTS_DIR, "runs.jsonl")
SUMMARY_PATH = os.path.join(RESULTS_DIR, "summary.json")


def main():
    with open(RUNS_PATH, encoding="utf-8") as f:
        runs = [json.loads(line) for line in f if line.strip()]

    failed = 0
    for i, run in enumerate(runs, start=1):
        if not run["answerable"]:
            continue
        context = build_context(run["retrieved"])
        judged = judge_answer(run["question"], run["answer"], context)
        if "error" in judged:
            failed += 1
        run["judge"] = judged
        print(f"  [{i}/{len(runs)}] {run['id']} k={run['k']} "
              f"judge={'ok' if 'error' not in judged else judged['error']}",
              flush=True)

    with open(RUNS_PATH, "w", encoding="utf-8") as f:
        for run in runs:
            f.write(json.dumps(run, ensure_ascii=False) + "\n")

    summaries = {}
    for k in sorted({r["k"] for r in runs}):
        summaries[f"k={k}"] = aggregate([r for r in runs if r["k"] == k])

    with open(SUMMARY_PATH, "w", encoding="utf-8") as f:
        json.dump(summaries, f, ensure_ascii=False, indent=2)

    print(f"\nСудья не смог оценить: {failed} из {len(runs)}")
    print(json.dumps(summaries, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
