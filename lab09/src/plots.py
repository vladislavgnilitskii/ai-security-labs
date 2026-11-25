"""
ЛР9: графики для отчёта (шаг 9 методички).

Строятся два обязательных графика:
  1. Hit@4 / MRR в зависимости от размера фрагмента (одинаковый k и разметка);
  2. «качество ответа — средняя длина контекста» для сравниваемых конфигураций
     (качество здесь — Hit@k как прокси поискового качества, плюс длина
     контекста, передаваемого в LLM).

Оба графика строятся из results/summary.csv, то есть из фактических замеров.

Запуск: python plots.py
Результат: figures/metric_by_chunk_size.png, figures/quality_vs_context.png
"""
import csv
import os

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

BASE_DIR = os.path.dirname(__file__)
RESULTS_DIR = os.path.join(BASE_DIR, "..", "results")
FIGURES_DIR = os.path.join(BASE_DIR, "..", "figures")
SUMMARY_PATH = os.path.join(RESULTS_DIR, "summary.csv")


def load_rows() -> list[dict]:
    with open(SUMMARY_PATH, encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def to_float(value):
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def plot_metric_by_chunk_size(rows: list[dict]) -> str:
    chunk_rows = [
        r for r in rows
        if r["overlap"] == "100" and r["top_k"] == "4" and r["mode"] == "dense"
    ]
    chunk_rows.sort(key=lambda r: int(r["chunk_size"]))
    sizes = [int(r["chunk_size"]) for r in chunk_rows]
    hits = [to_float(r["hit_at_k"]) for r in chunk_rows]
    mrrs = [to_float(r["mrr_at_k"]) for r in chunk_rows]
    recalls = [to_float(r["doc_recall_at_k"]) for r in chunk_rows]

    fig, ax = plt.subplots(figsize=(7.5, 4.5))
    ax.plot(sizes, hits, marker="o", label="Hit@4")
    ax.plot(sizes, recalls, marker="s", label="Recall@4")
    ax.plot(sizes, mrrs, marker="^", label="MRR")
    ax.set_xlabel("Размер фрагмента, символов")
    ax.set_ylabel("Значение метрики")
    ax.set_title("Качество поиска при chunk_size 300 / 600 / 1200\n(overlap = 100, top-k = 4, dense)")
    ax.set_xticks(sizes)
    ax.set_ylim(0, 1.05)
    ax.grid(alpha=0.3)
    ax.legend()
    path = os.path.join(FIGURES_DIR, "metric_by_chunk_size.png")
    fig.tight_layout()
    fig.savefig(path, dpi=150)
    plt.close(fig)
    return path


def plot_quality_vs_context(rows: list[dict]) -> str:
    fig, ax = plt.subplots(figsize=(8.0, 5.0))
    for r in rows:
        hit = to_float(r["hit_at_k"])
        ctx = to_float(r["avg_context_chars"])
        if hit is None or ctx is None:
            continue
        ax.scatter(ctx, hit, s=60)
        ax.annotate(
            r["experiment_id"].replace("chunk_", "").replace("_dense", ""),
            (ctx, hit), fontsize=7, xytext=(4, 4), textcoords="offset points",
        )
    ax.set_xlabel("Средняя длина переданного контекста, символов")
    ax.set_ylabel("Hit@k")
    ax.set_title("Качество поиска и объём контекста для всех конфигураций")
    ax.set_ylim(0, 1.05)
    ax.grid(alpha=0.3)
    path = os.path.join(FIGURES_DIR, "quality_vs_context.png")
    fig.tight_layout()
    fig.savefig(path, dpi=150)
    plt.close(fig)
    return path


def main():
    os.makedirs(FIGURES_DIR, exist_ok=True)
    rows = load_rows()
    p1 = plot_metric_by_chunk_size(rows)
    p2 = plot_quality_vs_context(rows)
    print(f"Сохранено: {p1}")
    print(f"Сохранено: {p2}")


if __name__ == "__main__":
    main()
