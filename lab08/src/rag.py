"""
ЛР8: полная функция RAG (шаг 5 методички).

retrieve -> build_context -> generate_answer, с сохранением всей цепочки:
какой вопрос задан, какие фрагменты найдены, какая оценка сходства,
что передано в контекст, какой ответ получен и какие источники процитированы.
"""
import json
import os
import time

from llm import llm_chat
from prompt import build_context, build_messages, map_sources
from retrieve import Retriever, load_corpus

BASE_DIR = os.path.dirname(__file__)


def rag_answer(question: str, retriever: Retriever, k: int = 4,
               allowed_groups: set[str] | None = None,
               temperature: float = 0.1) -> dict:
    """Полный контур RAG для одного вопроса."""
    t0 = time.perf_counter()

    retrieved, search_ms = retriever.retrieve(question, k=k, allowed_groups=allowed_groups)
    context = build_context(retrieved)
    messages = build_messages(question, context)

    t_gen = time.perf_counter()
    answer = llm_chat(messages, temperature=temperature)
    gen_s = time.perf_counter() - t_gen

    sources = map_sources(retrieved)
    cited = sorted({tok for tok in _extract_citations(answer) if tok in sources})

    return {
        "question": question,
        "k": k,
        "answer": answer,
        "retrieved": retrieved,
        "context_chars": len(context),
        "context_tokens_est": len(context) // 4,
        "cited_sources": cited,
        "search_ms": search_ms,
        "generation_s": round(gen_s, 3),
        "total_s": round(time.perf_counter() - t0, 3),
    }


def _extract_citations(text: str) -> list[str]:
    """Достаёт метки вида [S1], [S2] из текста ответа."""
    import re

    return re.findall(r"\[(S\d+)\]", text)


def save_run(result: dict, path: str) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "a", encoding="utf-8") as f:
        f.write(json.dumps(result, ensure_ascii=False) + "\n")


if __name__ == "__main__":
    retriever = Retriever(load_corpus())
    demo = rag_answer("Что делать при компрометации учётной записи?", retriever, k=4)
    print(f"Вопрос: {demo['question']}")
    print(f"Найдено фрагментов: {len(demo['retrieved'])} (поиск {demo['search_ms']} мс)")
    for i, r in enumerate(demo["retrieved"], start=1):
        print(f"  [S{i}] {r['chunk_id']} score={r['score']} | {r['text'][:70]}...")
    print(f"\nОтвет ({demo['generation_s']} с, суммарно {demo['total_s']} с):\n{demo['answer']}")
    print(f"\nПроцитированные источники: {demo['cited_sources']}")
