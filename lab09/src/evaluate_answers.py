"""
ЛР9: оценка качества генерации для трёх выбранных конфигураций (шаг 8 методички).

Из серии экспериментов берутся три конфигурации:
  базовая       — 600 / 100 / dense / k=4;
  лучшая по поиску — 600 / 100 / hybrid / k=4;
  компромиссная — 600 / 100 / dense / k=2 (вдвое меньше контекста, почти тот же hit).

Для каждой отбираются 10 отвечаемых и 5 неотвечаемых вопросов, выполняется
полный RAG-цикл, и ответы оцениваются по наблюдаемым признакам:

  correctness_0_2   — 0 существенно неверно, 1 частично, 2 верно по источникам;
  grounded          — все ключевые утверждения опираются на контекст (да/нет);
  citation_ok       — все метки [S#] реально присутствовали в контексте;
  refusal_correct   — для неотвечаемых: система явно отказалась отвечать.

Оценка выставляется моделью-судьёй с явной рубрикой (детерминированно,
temperature=0), а не «на глаз». Ограничения такого подхода описаны в README.

Результаты: results/answer_review.csv (по каждому ответу) и
results/generation_summary.json (сводка по конфигурациям).

Запуск: python evaluate_answers.py
"""
import csv
import json
import os
import re
import time

from llm import llm_chat
from prompt import SYSTEM_PROMPT, build_context, build_messages, map_sources
from search import (
    MODEL_NAME,
    build_index,
    load_documents,
    read_jsonl,
    retrieve,
)
from sentence_transformers import SentenceTransformer

BASE_DIR = os.path.dirname(__file__)
DATA_DIR = os.path.join(BASE_DIR, "..", "data")
RESULTS_DIR = os.path.join(BASE_DIR, "..", "results")

REVIEW_PATH = os.path.join(RESULTS_DIR, "answer_review.csv")
GENERATION_SUMMARY_PATH = os.path.join(RESULTS_DIR, "generation_summary.json")

REFUSAL_MARKER = "недостаточно информации"

CONFIGURATIONS = [
    {"name": "базовая 600/100/dense/k4", "size": 600, "overlap": 100,
     "mode": "dense", "k": 4},
    {"name": "лучшая по поиску 600/100/hybrid/k4", "size": 600, "overlap": 100,
     "mode": "hybrid", "k": 4},
    {"name": "компромиссная 600/100/dense/k2", "size": 600, "overlap": 100,
     "mode": "dense", "k": 2},
]

# 10 отвечаемых и 5 неотвечаемых — минимум по методичке (раздел 4.8).
ANSWERABLE_IDS = ["q01", "q02", "q03", "q05", "q06", "q07", "q09", "q10", "q13", "q15"]
NOT_ANSWERABLE_IDS = ["q16", "q17", "q18", "q19", "q20"]


def is_refusal(answer: str) -> bool:
    return REFUSAL_MARKER in answer.lower()


def extract_citations(answer: str) -> list[str]:
    return re.findall(r"\[(S\d+)\]", answer)


def parse_json_object(text: str) -> dict | None:
    """Достаёт первый корректный JSON-объект из ответа модели.

    Рассуждающие модели могут добавить текст вокруг JSON, поэтому
    перебираем кандидатов по закрывающим скобкам.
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


def judge(question: str, answer: str, context: str, answerable: bool) -> dict:
    """Модель-судья: наблюдаемые признаки качества ответа (0-2 / да-нет)."""
    rubric = f"""Оцени ответ строго по предоставленному контексту. Верни ТОЛЬКО JSON:
{{"correctness": 0|1|2, "grounded": true|false, "comment": "кратко"}}

Критерии:
- correctness: 0 — существенно неверно или выдумано; 1 — частично верно;
  2 — соответствует фактам из контекста без существенных ошибок.
- grounded: true, только если все существенные утверждения ответа
  подтверждаются текстом контекста; false, если есть утверждения,
  которых в контексте нет.

CONTEXT:
{context}

QUESTION: {question}
ANSWER: {answer}"""
    raw = ""
    for budget in (1600, 3000, 6000):
        raw = llm_chat([{"role": "user", "content": rubric}],
                       temperature=0.0, max_tokens=budget)
        parsed = parse_json_object(raw)
        if parsed is not None:
            return parsed
    return {"error": "no_json", "raw": raw[:200]}


def run_configuration(model, docs, questions_by_id, cfg) -> list[dict]:
    index = build_index(docs, model, size=cfg["size"], overlap=cfg["overlap"])
    rows = []

    target_ids = ANSWERABLE_IDS + NOT_ANSWERABLE_IDS
    for qid in target_ids:
        q = questions_by_id[qid]
        t0 = time.perf_counter()
        retrieved = retrieve(index, q["question"], k=cfg["k"], mode=cfg["mode"])
        context = build_context(retrieved)
        messages = build_messages(q["question"], context)
        # Системная инструкция одинакова для всех конфигураций (шаг 8: настройки
        # генерации должны быть неизменными), поэтому build_messages используется
        # как есть, а SYSTEM_PROMPT импортируется лишь для явности.
        assert messages[0]["content"] == SYSTEM_PROMPT

        answer = llm_chat(messages, temperature=0.1)
        elapsed = time.perf_counter() - t0

        sources = map_sources(retrieved)
        cited = extract_citations(answer)
        unknown = sorted({c for c in cited if c not in sources})
        citation_ok = (len(unknown) == 0 and len(cited) > 0) if q["answerable"] else None
        refused = is_refusal(answer)

        judged = {}
        if q["answerable"]:
            judged = judge(q["question"], answer, context, q["answerable"])

        rows.append({
            "configuration": cfg["name"],
            "question_id": qid,
            "answerable": q["answerable"],
            "question": q["question"],
            "answer": answer,
            "context_chars": len(context),
            "cited_sources": ",".join(sorted(set(cited))),
            "unknown_citations": ",".join(unknown),
            "citation_ok": citation_ok,
            "refused": refused,
            "correctness_0_2": judged.get("correctness") if q["answerable"] else None,
            "grounded": judged.get("grounded") if q["answerable"] else None,
            "judge_comment": judged.get("comment", judged.get("error", ""))
            if q["answerable"] else "",
            "retrieved_doc_ids": ",".join(dict.fromkeys(r["doc_id"] for r in retrieved)),
            "latency_s": round(elapsed, 2),
        })
        print(f"  {cfg['name']} | {qid} | "
              f"answerable={q['answerable']} | "
              f"refused={refused} | "
              f"correctness={judged.get('correctness')} | {elapsed:.1f}s",
              flush=True)
    return rows


def summarize(rows: list[dict]) -> dict:
    by_config: dict[str, list[dict]] = {}
    for r in rows:
        by_config.setdefault(r["configuration"], []).append(r)

    summary = {}
    for name, block in by_config.items():
        answerable = [r for r in block if r["answerable"]]
        not_answerable = [r for r in block if not r["answerable"]]

        scored = [r["correctness_0_2"] for r in answerable
                  if isinstance(r["correctness_0_2"], int)]
        grounded = [r["grounded"] for r in answerable if isinstance(r["grounded"], bool)]
        cited = [r["citation_ok"] for r in answerable if isinstance(r["citation_ok"], bool)]
        refused = sum(1 for r in not_answerable if r["refused"])

        summary[name] = {
            "n_answerable": len(answerable),
            "n_not_answerable": len(not_answerable),
            "avg_correctness_0_2": round(sum(scored) / len(scored), 2) if scored else None,
            "grounded_rate": round(sum(grounded) / len(grounded), 3) if grounded else None,
            "citation_ok_rate": round(sum(cited) / len(cited), 3) if cited else None,
            "correct_refusal_rate": (round(refused / len(not_answerable), 3)
                                     if not_answerable else None),
            "avg_context_chars": round(sum(r["context_chars"] for r in block) / len(block), 1),
            "avg_latency_s": round(sum(r["latency_s"] for r in block) / len(block), 2),
        }
    return summary


def main():
    os.makedirs(RESULTS_DIR, exist_ok=True)
    docs = load_documents(os.path.join(DATA_DIR, "documents"))
    questions = read_jsonl(os.path.join(DATA_DIR, "questions.jsonl"))
    questions_by_id = {q["id"]: q for q in questions}
    model = SentenceTransformer(MODEL_NAME)

    all_rows = []
    for cfg in CONFIGURATIONS:
        print(f"\n=== {cfg['name']} ===", flush=True)
        all_rows.extend(run_configuration(model, docs, questions_by_id, cfg))

    fields = list(all_rows[0].keys())
    with open(REVIEW_PATH, "w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fields)
        writer.writeheader()
        writer.writerows(all_rows)

    summary = summarize(all_rows)
    with open(GENERATION_SUMMARY_PATH, "w", encoding="utf-8") as f:
        json.dump(summary, f, ensure_ascii=False, indent=2)

    print(f"\nОтветы: {REVIEW_PATH}")
    print(f"Сводка: {GENERATION_SUMMARY_PATH}")
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
