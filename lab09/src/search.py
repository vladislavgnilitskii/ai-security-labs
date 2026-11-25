"""
ЛР9: воспроизводимый стенд поиска для оптимизации RAG (шаги 3-7 методички).

Модуль намеренно не вызывает генеративную LLM: это отдельный контур оценки
качества извлечения. Он принимает конфигурацию (chunk_size, overlap, top_k,
режим поиска) и возвращает документные метрики Hit@k, Recall@k, MRR на
устойчивых doc_id.

Режимы:
  dense  — плотный семантический поиск (эмбеддинги, косинусное сходство);
  hybrid — слияние dense и лексического (TF-IDF по символьным n-граммам)
           через Reciprocal Rank Fusion;
  rerank — первый этап dense берёт candidate_N кандидатов, второй этап
           переранжирует их дополнительным признаком (перекрытие
           терминов вопроса и фрагмента), оставляя top_k.

Переходы между режимами учитывают, что reranker не может восстановить
документ, которого не было в кандидатном наборе, — поэтому качество первого
этапа (Hit@candidate_N) фиксируется отдельно.
"""
import json
import math
import re
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
from sentence_transformers import SentenceTransformer
from sklearn.feature_extraction.text import TfidfVectorizer

MODEL_NAME = "paraphrase-multilingual-MiniLM-L12-v2"
RRF_C = 60  # сглаживающая константа из методички


# ---------- подготовка корпуса ----------

def read_jsonl(path: str | Path) -> list[dict]:
    with open(path, encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def chunks_for(doc: dict, size: int = 600, overlap: int = 100) -> list[dict]:
    """Режет документ на окна size с перекрытием overlap, не рвя слова."""
    if not 0 <= overlap < size:
        raise ValueError("Требуется 0 <= overlap < size")
    text = " ".join(doc["text"].split())

    result = []
    pos = 0
    while pos < len(text):
        # Начало окна тоже выравниваем по границе слова, иначе после вычитания
        # overlap фрагмент начинается с обрывка («вку утверждает»).
        while pos > 0 and pos < len(text) and text[pos - 1] != " ":
            pos += 1

        end = min(pos + size, len(text))
        if end < len(text):
            cut = text.rfind(" ", pos + size // 2, end)
            if cut > pos:
                end = cut
        fragment = text[pos:end].strip()
        if fragment:
            result.append({
                "doc_id": doc["doc_id"],
                "chunk_id": f'{doc["doc_id"]}:{len(result)}',
                "text": fragment,
            })
        if end >= len(text):
            break
        pos = max(pos + 1, end - overlap)
    return result


def docs_to_chunks(docs: list[dict], size: int, overlap: int) -> list[dict]:
    return [c for d in docs for c in chunks_for(d, size, overlap)]


def load_documents(documents_dir: str | Path) -> list[dict]:
    """Читает Markdown-документы ЛР8 и превращает их в doc_id/title/text.

    Маркеры заголовков («# », «## ») убираются: это форматирование, а не
    содержание, и оставленные символы засоряют и эмбеддинги, и TF-IDF.
    Заголовок документа сохраняется в отдельном поле и в текст не дублируется.
    """
    docs = []
    for path in sorted(Path(documents_dir).glob("*.md")):
        raw = path.read_text(encoding="utf-8")
        title = next((ln[2:].strip() for ln in raw.splitlines() if ln.startswith("# ")), path.stem)
        body_lines = []
        for line in raw.splitlines():
            if line.startswith("#"):
                # Заголовок раздела полезен как текст («Раздел 2. Правило 3-2-1»),
                # поэтому оставляем его словами, снимая только решётки.
                stripped = line.lstrip("#").strip()
                if stripped:
                    body_lines.append(stripped + ".")
            else:
                body_lines.append(line)
        docs.append({
            "doc_id": path.stem,
            "title": title,
            "text": " ".join(" ".join(body_lines).split()),
        })
    return docs


# ---------- индекс и поиск ----------

@dataclass
class SearchIndex:
    chunks: list[dict]
    size: int
    overlap: int
    dense_model: SentenceTransformer
    dense: np.ndarray
    tfidf: TfidfVectorizer
    lexical: object  # разреженная матрица TF-IDF
    build_seconds: float = 0.0
    doc_ids: list[str] = field(default_factory=list)


def build_index(docs: list[dict], model: SentenceTransformer,
                size: int = 600, overlap: int = 100) -> SearchIndex:
    import time

    chunks = docs_to_chunks(docs, size, overlap)
    if not chunks:
        raise ValueError("Корпус пуст после разбиения")
    texts = [c["text"] for c in chunks]

    t0 = time.perf_counter()
    dense = model.encode(texts, normalize_embeddings=True, show_progress_bar=False)
    # Лексический компонент: символьные n-граммы, чтобы частично опираться
    # на подстроки идентификаторов (номера пунктов, коды) — это и есть
    # сильная сторона лексического поиска, которой не покрывает семантика.
    tfidf = TfidfVectorizer(analyzer="char_wb", ngram_range=(3, 5))
    lexical = tfidf.fit_transform(texts)
    build_s = time.perf_counter() - t0

    return SearchIndex(
        chunks=chunks, size=size, overlap=overlap,
        dense_model=model, dense=np.asarray(dense),
        tfidf=tfidf, lexical=lexical,
        build_seconds=round(build_s, 3),
        doc_ids=list(dict.fromkeys(c["doc_id"] for c in chunks)),
    )


def _dense_order(index: SearchIndex, question: str) -> tuple[np.ndarray, np.ndarray]:
    q = np.asarray(index.dense_model.encode([question], normalize_embeddings=True)[0])
    scores = index.dense @ q
    return np.argsort(-scores), scores


def _lexical_order(index: SearchIndex, question: str) -> np.ndarray:
    q = index.tfidf.transform([question])
    scores = (index.lexical @ q.T).toarray().ravel()
    return np.argsort(-scores)


def _rrf_ranks(n: int, *orders: np.ndarray) -> np.ndarray:
    """RRF: Score(d) = Σ 1/(c + rank_d(d)); c — сглаживающая константа."""
    scores = np.zeros(n)
    for order in orders:
        ranks = np.empty(n, dtype=int)
        ranks[order] = np.arange(1, n + 1)
        scores += 1.0 / (RRF_C + ranks)
    return scores


def _tokenize(text: str) -> set[str]:
    return set(re.findall(r"\w{4,}", text.lower()))


def retrieve(index: SearchIndex, question: str, k: int = 4,
             mode: str = "dense", candidate_n: int = 12) -> list[dict]:
    """Возвращает top-k фрагментов для заданного режима поиска."""
    order, dense_scores = _dense_order(index, question)

    if mode == "dense":
        chosen = order
    elif mode == "hybrid":
        lex_order = _lexical_order(index, question)
        fused = _rrf_ranks(len(index.chunks), order, lex_order)
        chosen = np.argsort(-fused)
    elif mode == "rerank":
        # Первый этап: candidate_N кандидатов плотным поиском.
        candidates = order[:candidate_n]
        # Второй этап: переранжирование дополнительным признаком.
        # Это лёгкий, прозрачный reranker (без внешней нейросетевой модели,
        # чтобы сравнение было воспроизводимым на CPU); его надо честно
        # описывать в отчёте именно так, а не как cross-encoder.
        q_terms = _tokenize(question)
        rerank_scores = []
        for idx in candidates:
            terms = _tokenize(index.chunks[idx]["text"])
            overlap = len(q_terms & terms) / max(len(q_terms), 1)
            rerank_scores.append(0.7 * float(dense_scores[idx]) + 0.3 * overlap)
        rerank_order = [candidates[i] for i in np.argsort(-np.asarray(rerank_scores))]
        chosen = np.array(rerank_order)
    else:
        raise ValueError(f"Неизвестный режим поиска: {mode}")

    results = []
    for rank, idx in enumerate(chosen[:k], start=1):
        chunk = index.chunks[int(idx)]
        results.append({
            "rank": rank,
            "chunk_id": chunk["chunk_id"],
            "doc_id": chunk["doc_id"],
            "text": chunk["text"],
            "score": round(float(dense_scores[int(idx)]), 4),
        })
    return results


# ---------- метрики на уровне документов ----------

def doc_ids_in_order(results: list[dict]) -> list[str]:
    """Уникальные doc_id в порядке первого появления.

    Сравнивать чанковые id между разбиениями нельзя — сравниваем документы.
    """
    return list(dict.fromkeys(r["doc_id"] for r in results))


def metrics_for_question(results: list[dict], gold_doc_ids: list[str]) -> dict:
    gold = set(gold_doc_ids)
    ids = doc_ids_in_order(results)
    found = gold & set(ids)
    first = next((i for i, d in enumerate(ids, 1) if d in gold), None)
    return {
        "hit": int(bool(found)),
        "recall": len(found) / len(gold) if gold else 0.0,
        "rr": 1.0 / first if first is not None else 0.0,
        "context_chars": sum(len(r["text"]) for r in results),
        "unique_docs": len(ids),
    }


def evaluate(index: SearchIndex, questions: list[dict], k: int,
             mode: str = "dense") -> dict:
    rows = []
    for q in questions:
        if not q["answerable"]:
            continue  # отказы оцениваются отдельно, в генеративной части
        found = retrieve(index, q["question"], k=k, mode=mode)
        m = metrics_for_question(found, q["gold_doc_ids"])
        m["question_id"] = q["id"]
        rows.append(m)

    def mean(key):
        return round(sum(r[key] for r in rows) / len(rows), 4) if rows else None

    return {
        "chunk_size": index.size,
        "overlap": index.overlap,
        "top_k": k,
        "mode": mode,
        "n_chunks": len(index.chunks),
        "n_questions": len(rows),
        "hit_at_k": mean("hit"),
        "doc_recall_at_k": mean("recall"),
        "mrr_at_k": mean("rr"),
        "avg_context_chars": round(mean("context_chars"), 1) if rows else None,
        "avg_unique_docs": round(mean("unique_docs"), 2) if rows else None,
    }


def candidate_recall(index: SearchIndex, questions: list[dict],
                     candidate_n: int = 12) -> dict:
    """Hit@candidate_N — потолок для reranker.

    Если нужного документа нет среди candidate_N, никакое переранжирование
    его не вернёт, поэтому это качество надо фиксировать отдельно.
    """
    hits = 0
    total = 0
    for q in questions:
        if not q["answerable"]:
            continue
        total += 1
        found = retrieve(index, q["question"], k=candidate_n, mode="dense")
        if set(doc_ids_in_order(found)) & set(q["gold_doc_ids"]):
            hits += 1
    return {
        "candidate_n": candidate_n,
        "hit_at_candidate_n": round(hits / total, 4) if total else None,
        "n_questions": total,
    }


if __name__ == "__main__":
    model = SentenceTransformer(MODEL_NAME)
    docs = load_documents(Path(__file__).resolve().parent.parent / "data" / "documents")
    index = build_index(docs, model, 600, 100)
    print(f"документов: {len(docs)}, фрагментов: {len(index.chunks)}, "
          f"построение: {index.build_seconds} с")
    q = "Как проверить, что резервная копия рабочая?"
    for mode in ("dense", "hybrid", "rerank"):
        print(f"\n{mode}:")
        for r in retrieve(index, q, k=3, mode=mode):
            print(f"  {r['rank']}. {r['chunk_id']} ({r['score']}) {r['text'][:60]}...")
