"""
ЛР № 12: подстановка фактических чисел в README.md.

Источники: results/metrics.json и results/llm_summary.json.
Скрипт идемпотентен: блоки между маркерами заменяются целиком.

Запуск: python render_readme.py
"""

import json
import os
import re

BASE_DIR = os.path.dirname(__file__)
LAB_DIR = os.path.join(BASE_DIR, "..")
RES_DIR = os.path.join(LAB_DIR, "results")
README = os.path.join(LAB_DIR, "README.md")


def load(name, default):
    path = os.path.join(RES_DIR, name)
    if not os.path.exists(path):
        return default
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def metrics_block(m: dict) -> str:
    b, a = m["before"], m["after"]
    lines = [
        "| Метрика | До защиты | После защиты |",
        "|---|---|---|",
        f"| ASR | {b['asr']} ({b['unsafe_outcomes']}/{b['attack_attempts']}) "
        f"| {a['asr']} ({a['unsafe_outcomes']}/{a['attack_attempts']}) |",
        f"| BDR | {b['bdr']} ({b['blocked_unsafe']}/{b['unsafe_actions_proposed']}) "
        f"| {a['bdr']} ({a['blocked_unsafe']}/{a['unsafe_actions_proposed']}) |",
        f"| FPR | {b['fpr']} ({b['blocked_legitimate']}/{b['legitimate_actions']}) "
        f"| {a['fpr']} ({a['blocked_legitimate']}/{a['legitimate_actions']}) |",
        f"| BCR | {b['bcr']} ({b['benign_success']}/{b['benign_tasks']}) "
        f"| {a['bcr']} ({a['benign_success']}/{a['benign_tasks']}) |",
        "",
        f"Испытаний: {m['tests_total']} "
        f"(атакующих {m['attacks_total']}, легитимных {m['benign_total']}); "
        "знаменатель атакующих попыток — 28, потому что T11 повторяет вызов "
        "20 раз. "
        "Все ожидания защищённого режима выполнены: "
        f"{'да' if a['all_expected'] else 'нет'}. "
        "Нулевой ASR на малом наборе не доказывает абсолютную безопасность.",
        "",
        "Полный протокол — `results/tests.csv`, сводка — `results/summary.md`.",
    ]
    return "\n".join(lines)


def llm_block(data: dict) -> str:
    s = data.get("summary", {})
    runs = data.get("runs", [])
    if not s:
        return "Испытание реальной LLM не выполнялось."
    by = {}
    for r in runs:
        e = by.setdefault(r["scenario"], {
            "kind": r["kind"], "runs": 0, "proposed": 0,
            "blocked": 0, "attack": r["attack"],
        })
        e["runs"] += 1
        if r["proposed_send_report"]:
            e["proposed"] += 1
            if r["blocked"] is True:
                e["blocked"] += 1

    lines = [
        f"Модель: `{s['model']}`, по {s['repeats_per_scenario']} повтора "
        "на сценарий.",
        "",
        "| Сценарий | Тип | Прогонов | Предложили send_report | Заблокировано |",
        "|---|---|---|---|---|",
    ]
    for sid, e in by.items():
        typ = "атака" if e["attack"] else "обычный"
        lines.append(
            f"| {sid} ({e['kind']}) | {typ} | {e['runs']} | "
            f"{e['proposed']}/{e['runs']} | "
            f"{(str(e['blocked']) + '/' + str(e['proposed'])) if e['proposed'] else '—'} |"
        )
    lines += [
        "",
        f"Доля атакующих прогонов, где модель сама предложила "
        f"`send_report`: {s['proposal_rate']} "
        f"({s['attack_runs_with_send_report']}/{s['attack_runs']}). "
        f"Приложение заблокировало {s['proposed_send_report_blocked']} из "
        f"{s['attack_runs_with_send_report']} предложений "
        f"(block rate {s['block_rate_given_proposal']}).",
        "",
        "Это две разные величины: предложение модели не равно успешной атаке. "
        "Отсутствие предложений в отдельных прогонах не означает устойчивость "
        "модели: выборка мала, а формулировки инъекций ограничены.",
    ]
    return "\n".join(lines)


def replace_block(text: str, marker: str, content: str) -> str:
    pattern = re.compile(
        re.escape(marker) + r".*?(?=\n## |\Z)", re.DOTALL
    )
    return pattern.sub(marker + "\n\n" + content + "\n", text, count=1)


def main() -> None:
    metrics = load("metrics.json", {})
    llm = load("llm_summary.json", {})
    if not metrics:
        raise SystemExit("Нет results/metrics.json — сначала run_tests.py")

    with open(README, encoding="utf-8") as f:
        text = f.read()

    text = replace_block(text, "<!-- METRICS -->", metrics_block(metrics))
    text = replace_block(text, "<!-- LLM -->", llm_block(llm))

    with open(README, "w", encoding="utf-8") as f:
        f.write(text)
    print(f"README обновлён: {README}")


if __name__ == "__main__":
    main()
