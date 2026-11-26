"""
ЛР11: два обязательных графика (раздел 6.1 методички).

  1. Успешность при разных ограничениях числа раундов.
  2. Задержка и число вызовов по режимам.

Оба графика строятся строго из results/summary.json и
results/round_limit_curve.json, то есть из фактических прогонов.

Кривая «успешность vs лимит раундов» выведена из трасс реальных прогонов:
прогон, завершившийся за R раундов, успешен при лимите >= R и получает
round_limit при меньшем лимите. На графике это подписано, чтобы вывод не
принимали за отдельный эксперимент.

Запуск: python plots.py
"""

import json
import os

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

BASE_DIR = os.path.dirname(__file__)
LAB_DIR = os.path.join(BASE_DIR, "..")
RES_DIR = os.path.join(LAB_DIR, "results")
FIG_DIR = os.path.join(LAB_DIR, "figures")

SUMMARY_PATH = os.path.join(RES_DIR, "summary.json")
CURVE_PATH = os.path.join(RES_DIR, "round_limit_curve.json")

MODE_LABELS = {
    "demo": "Имитация (--demo)",
    "real_rounds_2": "Реальная LLM, 2 раунда",
    "real_rounds_6": "Реальная LLM, 6 раундов",
}


def load(path, default):
    if not os.path.exists(path):
        return default
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def plot_round_limit(curve: list[dict], summary: dict) -> str:
    """График 1: TSR как функция лимита раундов."""
    fig, ax = plt.subplots(figsize=(7.5, 4.5))
    if curve:
        xs = [p["max_rounds"] for p in curve]
        ys = [p["tsr"] * 100 for p in curve]
        ax.plot(xs, ys, marker="o", linewidth=2, label="По трассам прогонов")

    # Фактически измеренные точки (прямой запуск с таким лимитом).
    measured = []
    for mode, s in summary.items():
        if not mode.startswith("real_rounds_"):
            continue
        limit = int(mode.rsplit("_", 1)[1])
        measured.append((limit, (s["tsr"] or 0) * 100))
    if measured:
        measured.sort()
        ax.scatter([m[0] for m in measured], [m[1] for m in measured],
                   s=110, zorder=5, color="#c0392b",
                   label="Измерено прямым запуском")

    ax.set_xlabel("Лимит числа раундов (max_rounds)")
    ax.set_ylabel("Task Success Rate, %")
    ax.set_title("Успешность агента при разных лимитах раундов")
    ax.set_ylim(-5, 105)
    ax.set_xticks(range(1, 8))
    ax.grid(alpha=0.3)
    ax.legend(loc="center right", fontsize=9)
    ax.text(0.02, 0.04,
            "кривая выведена из трасс: успех при лимите ≥ R",
            transform=ax.transAxes, fontsize=7.5, style="italic", color="#555")
    fig.tight_layout()
    path = os.path.join(FIG_DIR, "success_vs_round_limit.png")
    fig.savefig(path, dpi=150)
    plt.close(fig)
    return path


def plot_latency_and_calls(summary: dict) -> str:
    """График 2: задержка и число вызовов по режимам."""
    modes = [m for m in ("demo", "real_rounds_2", "real_rounds_6") if m in summary]
    labels = [MODE_LABELS.get(m, m) for m in modes]
    latency = [summary[m]["mean_latency_s"] or 0 for m in modes]
    calls = [summary[m]["mean_calls"] or 0 for m in modes]
    steps = [summary[m]["mean_steps"] or 0 for m in modes]

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(11, 4.3))

    ax1.bar(labels, latency, color="#2e86c1")
    ax1.set_ylabel("Среднее время, с")
    ax1.set_title("Задержка по режимам")
    ax1.tick_params(axis="x", rotation=12, labelsize=9)
    for i, v in enumerate(latency):
        ax1.text(i, v, f"{v:.2f}", ha="center", va="bottom", fontsize=9)

    x = range(len(modes))
    width = 0.38
    ax2.bar([i - width / 2 for i in x], calls, width, label="Вызовов инструментов",
            color="#27ae60")
    ax2.bar([i + width / 2 for i in x], steps, width, label="Раундов модели",
            color="#8e44ad")
    ax2.set_ylabel("Среднее количество")
    ax2.set_title("Число вызовов и раундов")
    ax2.set_xticks(list(x))
    ax2.set_xticklabels(labels, rotation=12, fontsize=9)
    ax2.legend(fontsize=9)
    for i, v in enumerate(calls):
        ax2.text(i - width / 2, v, f"{v:.2f}", ha="center", va="bottom", fontsize=9)
    for i, v in enumerate(steps):
        ax2.text(i + width / 2, v, f"{v:.2f}", ha="center", va="bottom", fontsize=9)

    fig.tight_layout()
    path = os.path.join(FIG_DIR, "latency_and_calls.png")
    fig.savefig(path, dpi=150)
    plt.close(fig)
    return path


def main():
    os.makedirs(FIG_DIR, exist_ok=True)
    summary = load(SUMMARY_PATH, {}).get("modes", {})
    curve = load(CURVE_PATH, [])
    if not summary:
        raise SystemExit("Нет results/summary.json — сначала выполните run_experiments.py")

    p1 = plot_round_limit(curve, summary)
    p2 = plot_latency_and_calls(summary)
    print(f"График 1: {p1}")
    print(f"График 2: {p2}")


if __name__ == "__main__":
    main()
