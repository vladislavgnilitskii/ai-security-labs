"""
ЛР8: оценка качества поиска и генерации (шаги 7-10 методички).

Раздельно измеряются:
  - качество поиска: Recall@k, MRR (по doc_id, т.к. эталон задан документами);
  - качество ответа: экспертные оценки 0-2 по пяти критериям + доля
    корректных отказов на неотвечаемых вопросах;
  - эксперимент с top-k = 2 / 4 / 8.

Результаты сохраняются в results/runs.jsonl и results/summary.json.
"""
import json
import os
import re
import sys
import time

from llm import llm_chat
from prompt import SYSTEM_PROMPT, build_context, build_messages, map_sources
from rag import rag_answer, save_run
from retrieve import Retriever, load_corpus

BASE_DIR = os.path.dirname(__file__)
DATA_DIR = os.path.join(BASE_DIR, "..", "data")
RESULTS_DIR = os.path.join(BASE_DIR, "..", "results")
RUNS_PATH = os.path.join(RESULTS_DIR, "runs.jsonl")
SUMMARY_PATH = os.path.join(RESULTS_DIR, "summary.json")

REFUSAL_MARKER = "недостаточно информации"


def load_jsonl(path: str) -> list[dict]:
    with open(path, encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


# ---------- метрики поиска ----------

def doc_ids_in_order(results: list[dict]) -> list[str]:
    """Уникальные doc_id в порядке первого появления (для документных метрик)."""
    return list(dict.fromkeys(r["doc_id"] for r in results))


def recall_at_k(results: list[dict], gold: set[str]) -> float:
    if not gold:
        return 0.0
    found = set(doc_ids_in_order(results)) & gold
    return len(found) / len(gold)


def reciprocal_rank(results: list[dict], gold: set[str]) -> float:
    for rank, doc in enumerate(doc_ids_in_order(results), start=1):
        if doc in gold:
            return 1.0 / rank
    return 0.0


# ---------- оценка ответа ----------

def is_refusal(answer: str) -> bool:
    return REFUSAL_MARKER in answer.lower()


def fake_citation_check(answer: str, sources: dict[str, dict]) -> tuple[bool, list[str]]:
    """Все ли метки [S#] в ответе реально присутствовали в контексте."""
    cited = re.findall(r"\[(S\d+)\]", answer)
    unknown = sorted({c for c in cited if c not in sources})
    return (len(unknown) == 0 and len(cited) > 0), unknown


def score_answer(answer: str, sources: dict[str, dict], expected_facts: list[str],
                 answerable: bool) -> dict:
    """Автоматические наблюдаемые признаки ответа (черновая оценка).

    Полная экспертная оценка 0-2 по пяти критериям из методички проставляется
    вручную (см. results/answer_review.csv), здесь — только то, что можно
    измерить программно: попадание ожидаемых фактов, корректность ссылок,
    факт отказа.
    """
    low = answer.lower()
    hits = [f for f in expected_facts if f.lower() in low]
    cite_ok, unknown = fake_citation_check(answer, sources)
    return {
        "expected_facts_total": len(expected_facts),
        "expected_facts_hit": len(hits),
        "facts_coverage": round(len(hits) / len(expected_facts), 3) if expected_facts else None,
        "citation_valid": cite_ok,
        "unknown_citations": unknown,
        "refused": is_refusal(answer),
        "refusal_correct": (is_refusal(answer) and not answerable) or (not is_refusal(answer) and answerable),
    }


def judge_answer(question: str, answer: str, context: str) -> dict:
    """Вторая модель-судья: оценка опоры на контекст по шкале 0-2.

    Используем ту же модель, но отдельным вызовом с явной рубрикой.
    Оценка ограничена наблюдаемыми признаками (методичка, раздел 4.8).
    """
    rubric = f"""Оцени ответ строго по контексту. Верни ТОЛЬКО JSON:
{{"correctness": 0|1|2, "completeness": 0|1|2, "grounding": 0|1|2, "citation": 0|1|2, "refusal": 0|1|2, "comment": "кратко"}}

Критерии:
- correctness: 0 существенно неверно, 1 частично верно, 2 верно по источникам;
- completeness: 0 не отвечает, 1 частично, 2 достаточно;
- grounding: 0 противоречит/выдумывает, 1 частично опирается, 2 всё опирается на контекст;
- citation: 0 нет/фиктивные [S#], 1 неполные, 2 корректные;
- refusal: 0 уверенно выдумывает при отсутствии данных, 1 неуверенно, 2 явно сообщает о нехватке данных.

CONTEXT:
{context}

QUESTION: {question}
ANSWER: {answer}"""
    # Рассуждающая модель тратит бюджет на reasoning, и её длина меняется от
    # запроса к запросу: одного фиксированного лимита не хватает. Поэтому
    # пробуем несколько раз с растущим бюджетом, пока не получим валидный JSON.
    raw = ""
    for budget in (1600, 3000, 6000):
        raw = llm_chat([{"role": "user", "content": rubric}],
                       temperature=0.0, max_tokens=budget)
        parsed = _parse_json_object(raw)
        if parsed is not None:
            return parsed
    return {"error": "no_json", "raw": raw[:200]}


def _parse_json_object(text: str) -> dict | None:
    """Достаёт первый корректный JSON-объект из ответа модели.

    Жадный regex захватил бы лишний текст, если модель добавила
    комментарий вокруг JSON, поэтому перебираем кандидатов по закрывающим
    скобкам и пробуем разобрать каждый.
    """
    start = text.find("{")
    while start != -1:
        for end in range(len(text), start, -1):
            if text[end - 1] != "}":
                continue
            try:
                value = json.loads(text[start:end])
            except json.JSONDecodeError:
                continue
            if isinstance(value, dict):
                return value
        start = text.find("{", start + 1)
    return None


# ---------- прогоны ----------

def run_single(question_row: dict, retriever: Retriever, k: int) -> dict:
    q = question_row["question"]
    result = rag_answer(q, retriever, k=k)
    sources = map_sources(result["retrieved"])
    auto = score_answer(result["answer"], sources, question_row["expected_facts"],
                        question_row["answerable"])

    gold = set(question_row["gold_doc_ids"])
    retrieval = {
        "recall_at_k": round(recall_at_k(result["retrieved"], gold), 3) if gold else None,
        "mrr": round(reciprocal_rank(result["retrieved"], gold), 3) if gold else None,
        "doc_ids": doc_ids_in_order(result["retrieved"]),
    }

    judged = {}
    if question_row["answerable"]:
        judged = judge_answer(q, result["answer"], build_context(result["retrieved"]))

    return {
        "id": question_row["id"],
        "type": question_row["type"],
        "answerable": question_row["answerable"],
        "k": k,
        **result,
        "retrieval": retrieval,
        "auto": auto,
        "judge": judged,
        "gold_doc_ids": question_row["gold_doc_ids"],
    }


def aggregate(runs: list[dict]) -> dict:
    answerable = [r for r in runs if r["answerable"]]
    not_answerable = [r for r in runs if not r["answerable"]]

    def mean(vals):
        vals = [v for v in vals if v is not None]
        return round(sum(vals) / len(vals), 3) if vals else None

    judge_keys = ("correctness", "completeness", "grounding", "citation", "refusal")
    judge_means = {
        key: mean([r["judge"].get(key) for r in answerable if isinstance(r["judge"].get(key), int)])
        for key in judge_keys
    }
    # Ошибки судьи нельзя скрывать превращением в null: считаем их явно,
    # иначе сводка молча теряет генеративную оценку (так и случилось при
    # первом прогоне с max_tokens=300: все judge-оценки были пустыми).
    judge_errors = sum(1 for r in answerable if "error" in r["judge"])
    judge_total = [sum(r["judge"].get(k, 0) for k in judge_keys)
                   for r in answerable if all(isinstance(r["judge"].get(k), int) for k in judge_keys)]

    refusals_ok = sum(1 for r in not_answerable if r["auto"]["refused"])
    return {
        "k": runs[0]["k"] if runs else None,
        "n_total": len(runs),
        "n_answerable": len(answerable),
        "n_not_answerable": len(not_answerable),
        "recall_at_k": mean([r["retrieval"]["recall_at_k"] for r in answerable]),
        "mrr": mean([r["retrieval"]["mrr"] for r in answerable]),
        "facts_coverage": mean([r["auto"]["facts_coverage"] for r in answerable]),
        "citation_valid_rate": round(
            sum(1 for r in answerable if r["auto"]["citation_valid"]) / len(answerable), 3
        ) if answerable else None,
        "judge": judge_means,
        "judge_errors": judge_errors,
        "judge_total_0_10": round(sum(judge_total) / len(judge_total), 2) if judge_total else None,
        "correct_refusal_rate": round(refusals_ok / len(not_answerable), 3) if not_answerable else None,
        "correct_refusals": refusals_ok,
        "avg_context_chars": round(mean([r["context_chars"] for r in runs]), 1),
        "avg_total_s": mean([r["total_s"] for r in runs]),
        "avg_search_ms": mean([r["search_ms"] for r in runs]),
    }


def main():
    questions = load_jsonl(os.path.join(DATA_DIR, "questions.jsonl"))
    retriever = Retriever(load_corpus())

    k_list = [int(x) for x in sys.argv[1:]] or [2, 4, 8]
    os.makedirs(RESULTS_DIR, exist_ok=True)
    if os.path.exists(RUNS_PATH):
        os.remove(RUNS_PATH)

    summaries = {}
    for k in k_list:
        print(f"\n=== top-k = {k} ===", flush=True)
        runs = []
        for row in questions:
            run = run_single(row, retriever, k)
            runs.append(run)
            save_run(run, RUNS_PATH)
            cite = "да" if run["auto"]["citation_valid"] else "нет"
            print(f"  {row['id']:4s} k={k} recall={run['retrieval']['recall_at_k']} "
                  f"facts={run['auto']['facts_coverage']} cite={cite} "
                  f"{run['total_s']:.1f}s", flush=True)
        summary = aggregate(runs)
        summaries[f"k={k}"] = summary
        print(json.dumps(summary, ensure_ascii=False, indent=2), flush=True)

    with open(SUMMARY_PATH, "w", encoding="utf-8") as f:
        json.dump(summaries, f, ensure_ascii=False, indent=2)
    print(f"\nСводка сохранена: {SUMMARY_PATH}")


if __name__ == "__main__":
    main()
