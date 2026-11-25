"""
ЛР8: загрузка документов и разбиение на фрагменты (шаги 1-2 методички).

Читает Markdown-документы из data/documents, режет их на фрагменты
фиксированного размера с перекрытием, сохраняет corpus.jsonl:
каждый фрагмент получает устойчивый chunk_id, источник и раздел.
"""
import json
import os
import re

BASE_DIR = os.path.dirname(__file__)
DATA_DIR = os.path.join(BASE_DIR, "..", "data")
DOCS_DIR = os.path.join(DATA_DIR, "documents")
CORPUS_PATH = os.path.join(DATA_DIR, "corpus.jsonl")

CHUNK_SIZE = 600
OVERLAP = 100

# Разграничение доступа моделируется метаданными (см. раздел 6.1 методички).
ACCESS_GROUP = {
    "policy_access.md": "all_staff",
    "policy_accounts.md": "all_staff",
    "policy_incident.md": "soc",
    "policy_backup.md": "infra",
    "policy_network.md": "infra",
    "policy_phishing.md": "all_staff",
    "policy_devsecops.md": "dev",
    "policy_kb_faq.md": "all_staff",
}


def clean(text: str) -> str:
    """Нормализация пробелов, чтобы границы фрагментов были предсказуемы."""
    return " ".join(text.split())


def split_sections(md_text: str) -> list[tuple[str, str]]:
    """Возвращает список (заголовок раздела, текст раздела), начиная с 'Введение'."""
    sections: list[tuple[str, str]] = []
    current_title = "Введение"
    current_lines: list[str] = []

    for line in md_text.splitlines():
        if line.startswith("## "):
            if current_lines:
                sections.append((current_title, "\n".join(current_lines)))
            current_title = line[3:].strip()
            current_lines = []
        elif line.startswith("# "):
            continue  # заголовок документа, не раздел
        else:
            current_lines.append(line)
    if current_lines:
        sections.append((current_title, "\n".join(current_lines)))
    return sections


def chunk_text(text: str, size: int = CHUNK_SIZE, overlap: int = OVERLAP) -> list[str]:
    """Режет текст на окна size с перекрытием overlap, стараясь не рвать слова."""
    if not 0 <= overlap < size:
        raise ValueError("Требуется 0 <= overlap < size")
    text = clean(text)
    pos, result = 0, []
    while pos < len(text):
        end = min(pos + size, len(text))
        if end < len(text):
            cut = text.rfind(" ", pos + size // 2, end)
            if cut > pos:
                end = cut
        fragment = text[pos:end].strip()
        if fragment:
            result.append(fragment)
        if end >= len(text):
            break
        pos = max(pos + 1, end - overlap)
    return result


def build_corpus(docs_dir: str = DOCS_DIR, out_path: str = CORPUS_PATH,
                 size: int = CHUNK_SIZE, overlap: int = OVERLAP) -> list[dict]:
    chunks: list[dict] = []
    for name in sorted(os.listdir(docs_dir)):
        if not name.endswith(".md"):
            continue
        with open(os.path.join(docs_dir, name), encoding="utf-8") as f:
            raw = f.read()
        for section_title, section_text in split_sections(raw):
            for piece in chunk_text(section_text, size, overlap):
                idx = len([c for c in chunks if c["source"] == name])
                chunks.append({
                    "chunk_id": f"{name[:-3]}:{idx:03d}",
                    "doc_id": name[:-3],
                    "source": name,
                    "section": section_title,
                    "access_group": ACCESS_GROUP.get(name, "all_staff"),
                    "text": piece,
                })
    with open(out_path, "w", encoding="utf-8") as f:
        for c in chunks:
            f.write(json.dumps(c, ensure_ascii=False) + "\n")
    return chunks


if __name__ == "__main__":
    result = build_corpus()
    by_source: dict[str, int] = {}
    for c in result:
        by_source[c["source"]] = by_source.get(c["source"], 0) + 1
    print(f"Всего фрагментов: {len(result)}")
    for src, n in sorted(by_source.items()):
        print(f"  {src}: {n}")
    avg = sum(len(c["text"]) for c in result) / max(len(result), 1)
    print(f"Средняя длина фрагмента: {avg:.0f} символов")
