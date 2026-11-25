"""
ЛР8: семантический поиск (шаг 1 методички).

Переиспользует подход ЛР7: эмбеддинги sentence-transformers, косинусное
сходство, top-k. Отличие — каждый результат несёт метаданные источника:
chunk_id, doc_id, source, section, access_group, score.
"""
import json
import os
import time

import numpy as np
from sentence_transformers import SentenceTransformer

BASE_DIR = os.path.dirname(__file__)
DATA_DIR = os.path.join(BASE_DIR, "..", "data")
RESULTS_DIR = os.path.join(BASE_DIR, "..", "results")
CORPUS_PATH = os.path.join(DATA_DIR, "corpus.jsonl")

MODEL_NAME = "paraphrase-multilingual-MiniLM-L12-v2"


def load_corpus(path: str = CORPUS_PATH) -> list[dict]:
    chunks = []
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                chunks.append(json.loads(line))
    return chunks


class Retriever:
    """Плоский векторный индекс поверх фрагментов корпуса."""

    def __init__(self, corpus: list[dict], model_name: str = MODEL_NAME):
        self.chunks = corpus
        self.model = SentenceTransformer(model_name)
        t0 = time.perf_counter()
        texts = [c["text"] for c in corpus]
        self.matrix = self.model.encode(
            texts, normalize_embeddings=True, show_progress_bar=False
        )
        self.build_seconds = round(time.perf_counter() - t0, 3)

    def retrieve(self, query: str, k: int = 4,
                 allowed_groups: set[str] | None = None) -> tuple[list[dict], float]:
        """Возвращает (top-k фрагментов, время поиска в мс).

        allowed_groups — необязательный ACL-фильтр по access_group,
        применяемый ДО выдачи результата (см. раздел 6 методички).
        """
        t0 = time.perf_counter()
        q = self.model.encode([query], normalize_embeddings=True)[0]
        scores = self.matrix @ q

        if allowed_groups is not None:
            mask = np.array([c["access_group"] in allowed_groups for c in self.chunks])
            scores = np.where(mask, scores, -np.inf)

        order = np.argsort(-scores)[:k]
        results = []
        for idx in order:
            chunk = self.chunks[idx]
            results.append({
                "chunk_id": chunk["chunk_id"],
                "doc_id": chunk["doc_id"],
                "source": chunk["source"],
                "section": chunk["section"],
                "access_group": chunk["access_group"],
                "text": chunk["text"],
                "score": round(float(scores[idx]), 4),
            })
        elapsed_ms = (time.perf_counter() - t0) * 1000
        return results, round(elapsed_ms, 2)


def save_index_info(retriever: Retriever, out_path: str | None = None) -> dict:
    info = {
        "model": MODEL_NAME,
        "chunks": len(retriever.chunks),
        "embedding_dim": int(retriever.matrix.shape[1]),
        "build_seconds": retriever.build_seconds,
    }
    out_path = out_path or os.path.join(RESULTS_DIR, "index_info.json")
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(info, f, ensure_ascii=False, indent=2)
    return info


if __name__ == "__main__":
    chunks = load_corpus()
    retriever = Retriever(chunks)
    info = save_index_info(retriever)
    print(json.dumps(info, ensure_ascii=False, indent=2))

    demo, ms = retriever.retrieve("что делать при компрометации учётной записи", k=3)
    print(f"\nДемо-запрос (поиск {ms} мс):")
    for r in demo:
        print(f"  [{r['score']:.3f}] {r['chunk_id']} | {r['section']} | {r['text'][:80]}...")
