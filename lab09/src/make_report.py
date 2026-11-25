"""
ЛР9: генерация отчёта .docx в соответствии с шаблоном предыдущих работ.

Оформление повторяет lab07/lab08:
  - Times New Roman 14 пт, межстрочный интервал 1.5, отступ после абзаца 6 пт;
  - титульная страница (вуз, ОТЧЁТ, тема, Омск 2026, таблица дисциплины);
  - разделы «1. …» жирным 16 пт, текст обычным 14 пт;
  - таблицы в стиле Light Grid Accent 1;
  - два обязательных графика вставляются из figures/*.png.

Числовые таблицы берутся из results/summary.csv, generation_summary.json
и candidate_recall.json, чтобы отчёт не содержал выдуманных значений.
"""
import csv
import json
import os

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.shared import Pt, Cm

BASE_DIR = os.path.dirname(__file__)
LAB_DIR = os.path.join(BASE_DIR, "..")
RESULTS_DIR = os.path.join(LAB_DIR, "results")
FIGURES_DIR = os.path.join(LAB_DIR, "figures")

SUMMARY_PATH = os.path.join(RESULTS_DIR, "summary.csv")
CANDIDATE_PATH = os.path.join(RESULTS_DIR, "candidate_recall.json")
GENERATION_PATH = os.path.join(RESULTS_DIR, "generation_summary.json")
ERRORS_PATH = os.path.join(RESULTS_DIR, "error_cases.json")
OUT_PATH = os.path.join(LAB_DIR, "Отчет_ЛР9_Гнилицкий.docx")

TITLE = "ОПТИМИЗАЦИЯ КАЧЕСТВА RAG"
SUBTITLE = ("Влияние размера фрагмента, перекрытия и top-k,\n"
            "гибридный поиск и переранжирование")
LAB_NO = 9

BODY_PT = Pt(14)
HEADING_PT = Pt(16)
TABLE_PT = Pt(10)

STUDENT = "Гнилицкий Владислав Александрович"
GROUP = "БИб-23Э1"
TEACHER = "Мазур В.А."
DISCIPLINE = "Искусственный интеллект и защита информации"


def setup_document() -> Document:
    doc = Document()
    section = doc.sections[0]
    section.page_width = Pt(612)
    section.page_height = Pt(792)
    section.left_margin = Pt(85)
    section.right_margin = Pt(42.5)
    section.top_margin = Pt(56.7)
    section.bottom_margin = Pt(56.7)

    normal = doc.styles["Normal"]
    normal.font.name = "Times New Roman"
    normal.font.size = BODY_PT
    pf = normal.paragraph_format
    pf.line_spacing = 1.5
    pf.space_after = Pt(6)
    return doc


def add_center(doc, text, size=BODY_PT, bold=False, space_after=Pt(6)):
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.space_after = space_after
    run = p.add_run(text)
    run.font.name = "Times New Roman"
    run.font.size = size
    run.font.bold = bold
    return p


def add_heading(doc, text, size=HEADING_PT):
    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(10)
    p.paragraph_format.space_after = Pt(6)
    run = p.add_run(text)
    run.font.name = "Times New Roman"
    run.font.size = size
    run.font.bold = True
    return p


def add_body(doc, text):
    p = doc.add_paragraph()
    run = p.add_run(text)
    run.font.name = "Times New Roman"
    run.font.size = BODY_PT
    return p


def add_code(doc, text):
    p = doc.add_paragraph()
    p.paragraph_format.line_spacing = 1.0
    p.paragraph_format.left_indent = Pt(18)
    run = p.add_run(text)
    run.font.name = "Courier New"
    run.font.size = Pt(10)
    return p


def add_table(doc, header: list[str], rows: list[list[str]]):
    table = doc.add_table(rows=1, cols=len(header))
    table.style = "Light Grid Accent 1"
    hdr = table.rows[0].cells
    for i, title in enumerate(header):
        hdr[i].text = ""
        p = hdr[i].paragraphs[0]
        run = p.add_run(title)
        run.font.name = "Times New Roman"
        run.font.size = TABLE_PT
        run.font.bold = True
    for row in rows:
        cells = table.add_row().cells
        for i, value in enumerate(row):
            cells[i].text = ""
            p = cells[i].paragraphs[0]
            run = p.add_run(str(value))
            run.font.name = "Times New Roman"
            run.font.size = TABLE_PT
    return table


def add_figure(doc, path: str, caption: str, width_cm: float = 15.0):
    if not os.path.exists(path):
        add_body(doc, f"[график не найден: {path}]")
        return
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.add_run().add_picture(path, width=Cm(width_cm))
    add_center(doc, caption, size=Pt(12), space_after=Pt(10))


def fmt(value, digits=3):
    if value is None:
        return "—"
    if isinstance(value, float):
        return f"{value:.{digits}f}"
    return str(value)


def fnum(mapping: dict, key: str, digits: int = 3) -> str:
    """Число из CSV-строки (все значения — строки) с округлением."""
    raw = mapping.get(key)
    if raw in (None, "", "None"):
        return "—"
    try:
        return fmt(float(raw), digits)
    except (TypeError, ValueError):
        return str(raw)


def load_rows() -> list[dict]:
    if not os.path.exists(SUMMARY_PATH):
        raise SystemExit(
            f"Нет файла {SUMMARY_PATH}. Сначала выполните: python src/run_experiments.py"
        )
    with open(SUMMARY_PATH, encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def load_json(path, default):
    if not os.path.exists(path):
        return default
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def title_page(doc):
    add_center(doc, "СИБИРСКИЙ ГОСУДАРСТВЕННЫЙ", space_after=Pt(0))
    add_center(doc, "АВТОМОБИЛЬНО-ДОРОЖНЫЙ УНИВЕРСИТЕТ (СибАДИ)", space_after=Pt(0))
    for _ in range(5):
        doc.add_paragraph()
    add_center(doc, "ОТЧЁТ", size=Pt(20), bold=True)
    add_center(doc, f"по лабораторной работе № {LAB_NO}", size=HEADING_PT, bold=True)
    doc.add_paragraph()
    add_center(doc, TITLE, size=Pt(15), bold=True)
    add_center(doc, SUBTITLE, size=BODY_PT)
    for _ in range(12):
        doc.add_paragraph()
    add_table(doc, ["Поле", "Значение"], [
        ["Дисциплина", DISCIPLINE],
        ["Преподаватель", TEACHER],
        ["Студент", STUDENT],
        ["Группа", GROUP],
    ])
    for _ in range(6):
        doc.add_paragraph()
    add_center(doc, "Омск, 2026")
    doc.add_page_break()


def build_report():
    rows = load_rows()
    candidate = load_json(CANDIDATE_PATH, {})
    generation = load_json(GENERATION_PATH, {})
    errors = load_json(ERRORS_PATH, [])
    by_id = {r["experiment_id"]: r for r in rows}

    doc = setup_document()
    title_page(doc)

    # 1. Цель
    add_heading(doc, "1. Титульная часть и цель работы")
    add_body(doc,
             "Цель — научиться измерять и целенаправленно улучшать качество RAG-системы: "
             "понять, как параметры разбиения и поиска (chunk_size, overlap, top-k) влияют на "
             "попадание нужного документа в контекст, сравнить плотный, гибридный и "
             "переранжированный поиск на одном и том же наборе вопросов и научиться отделять "
             "ошибки поиска от ошибок генерации. Работа опирается на корпус, контрольный набор "
             "и RAG-контур из ЛР8; новизна — управляемый стенд экспериментов и количественное "
             "сравнение конфигураций.")

    # 2. Среда
    add_heading(doc, "2. Программная среда и используемые модели")
    add_table(doc, ["Компонент", "Значение"], [
        ["Эмбеддинги (плотный поиск)", "paraphrase-multilingual-MiniLM-L12-v2, 384 изм., CPU"],
        ["Лексический компонент", "TF-IDF по символьным n-граммам (3–5)"],
        ["Слияние результатов", "Reciprocal Rank Fusion, константа c = 60"],
        ["Переранжирование", "линейная комбинация 0.7·dense + 0.3·перекрытие терминов"],
        ["Модель генерации", "nvidia/nemotron-3.5-super-vl:free (OpenRouter)"],
        ["Python / окружение", "Python 3.12, uv venv (общее окружение с ЛР8)"],
        ["Графики", "matplotlib, 150 dpi"],
    ])
    add_body(doc,
             "Ключевое отличие от ЛР8: вся измерительная часть (шаги 3–7) работает полностью "
             "офлайн, без обращения к генеративной модели. Зависимость от внешнего API "
             "сохраняется только на шаге 8 (оценка генерации), поэтому основные результаты "
             "воспроизводимы независимо от состояния сети. Это осознанное инженерное решение: "
             "качество поиска не должно измеряться через нестабильный внешний сервис.")

    # 3. Корпус и разбиение
    add_heading(doc, "3. Корпус, разбиение и исправленные дефекты")
    add_body(doc,
             "Используются 8 документов базы знаний и 20 контрольных вопросов из ЛР8 "
             "(15 отвечаемых, 5 неотвечаемых). Документы режутся на окна фиксированного размера "
             "с перекрытием. При первом прогоне обнаружены два дефекта разбиения, которые "
             "исправлены и отражены в коде честно, а не скрыты:")
    add_code(doc,
             "1) Маркеры Markdown (## Раздел 2. Правило 3-2-1) попадали в текст фрагмента\n"
             "   и засоряли и эмбеддинги, и TF-IDF.\n"
             "   Исправление: решётки снимаются, заголовок раздела остаётся словами\n"
             "   как смысловой сигнал.\n\n"
             "2) Начало окна после вычитания overlap попадало внутрь слова:\n"
             "   фрагменты вида «вку утверждает», «тическое восстановление».\n"
             "   Исправление: обе границы окна выравниваются по границе слова.")
    add_body(doc,
             "Дефект №2 был не косметическим: обрывок слова искажает эмбеддинг фрагмента и "
             "делает цитату в отчёте непроверяемой. Поэтому он исправлен до снятия основных "
             "замеров, а не после.")

    # 4. Методика измерений
    add_heading(doc, "4. Методика измерений")
    add_body(doc,
             "Каждая серия экспериментов меняет ОДИН фактор относительно базовой конфигурации "
             "(600 / 100 / dense / k=4). Это позволяет приписать наблюдаемый эффект конкретному "
             "параметру, а не их смеси.")
    add_body(doc,
             "Все метрики считаются на уровне документов (устойчивый doc_id), потому что при "
             "смене chunk_size идентификаторы фрагментов меняются и сравнивать их между "
             "конфигурациями некорректно:")
    add_code(doc,
             "Hit@k     — попал ли хотя бы один эталонный документ в top-k;\n"
             "Recall@k  — доля эталонных документов, попавших в top-k;\n"
             "MRR       — 1 / позиция первого эталонного документа в выдаче.")

    # 5. Размер фрагмента и перекрытие
    add_heading(doc, "5. Серия 1: размер фрагмента и перекрытие")
    size_rows = [by_id[i] for i in ("base_dense_600_100_k4", "chunk_300_100_dense_k4",
                                    "chunk_1200_100_dense_k4") if i in by_id]
    add_table(doc, ["Конфигурация", "Фрагментов", "Hit@4", "Recall@4", "MRR",
                    "Контекст, симв.", "Поиск, мс"], [
        [r["experiment_id"], r["n_chunks"], fnum(r, "hit_at_k"), fnum(r, "doc_recall_at_k"),
         fnum(r, "mrr_at_k"), fnum(r, "avg_context_chars", 0), fnum(r, "avg_search_ms", 1)]
        for r in size_rows
    ])
    add_body(doc,
             "Меньший фрагмент (300) повышает шанс точного совпадения по конкретному "
             "предложению, но хуже держит логическую мысль документа и даёт больше фрагментов; "
             "крупный (1200) сохраняет связный контекст, но размывает эмбеддинг и увеличивает "
             "объём передаваемого текста. Итог серии — компромисс, а не «чем больше/меньше, "
             "тем лучше».")

    overlap_rows = [by_id[i] for i in ("chunk_600_0_dense_k4", "base_dense_600_100_k4",
                                       "chunk_600_200_dense_k4") if i in by_id]
    add_table(doc, ["Конфигурация", "Фрагментов", "Hit@4", "Recall@4", "MRR",
                    "Контекст, симв."], [
        [r["experiment_id"], r["n_chunks"], fnum(r, "hit_at_k"), fnum(r, "doc_recall_at_k"),
         fnum(r, "mrr_at_k"), fnum(r, "avg_context_chars", 0)]
        for r in overlap_rows
    ])
    add_body(doc,
             "Перекрытие — страховка от разрезания факта границей окна. Нулевое перекрытие "
             "экономит фрагменты, но повышает риск «потерять» факт ровно на стыке; слишком "
             "большое перекрытие дублирует текст и повышает стоимость эмбеддингов и контекста.")

    add_figure(doc,
               os.path.join(FIGURES_DIR, "metric_by_chunk_size.png"),
               "Рисунок 1 — Качество поиска при chunk_size 300 / 600 / 1200 "
               "(overlap = 100, top-k = 4, dense)")

    # 6. top-k
    add_heading(doc, "6. Серия 2: глубина выдачи top-k")
    k_rows = [by_id[i] for i in ("chunk_600_100_dense_k2", "base_dense_600_100_k4",
                                 "chunk_600_100_dense_k8") if i in by_id]
    add_table(doc, ["Конфигурация", "Hit@k", "Recall@k", "MRR", "Средний контекст, симв."], [
        [r["experiment_id"], fnum(r, "hit_at_k"), fnum(r, "doc_recall_at_k"),
         fnum(r, "mrr_at_k"), fnum(r, "avg_context_chars", 0)]
        for r in k_rows
    ])
    add_body(doc,
             "Рост top-k улучшает Hit@k и Recall@k, но почти линейно увеличивает объём "
             "контекста, переданного в LLM, а значит задержку и стоимость. Важно, что часть "
             "этого прироста — «дешёвая»: нужный документ попадает в выдачу не потому, что "
             "ранжирование стало лучше, а потому что в контекст передаётся больше кандидатов. "
             "Поэтому рост top-k нельзя отождествлять с улучшением качества поиска.")

    # 7. Гипотеза о гибриде и переранжировании
    add_heading(doc, "7. Серия 3: гибридный поиск и переранжирование")
    hybrid_rows = [by_id[i] for i in ("base_dense_600_100_k4", "chunk_600_100_hybrid_k4",
                                      "chunk_600_100_rerank_k4") if i in by_id]
    add_table(doc, ["Конфигурация", "Hit@4", "Recall@4", "MRR", "Контекст, симв.",
                    "Поиск, мс"], [
        [r["experiment_id"], fnum(r, "hit_at_k"), fnum(r, "doc_recall_at_k"),
         fnum(r, "mrr_at_k"), fnum(r, "avg_context_chars", 0), fnum(r, "avg_search_ms", 1)]
        for r in hybrid_rows
    ])
    add_body(doc,
             "Гибридный поиск реализован через Reciprocal Rank Fusion: Score(d) = "
             "Σ 1/(c + rank_d(d)), c = 60, где один список — плотный (эмбеддинги), второй — "
             "лексический (TF-IDF по символьным n-граммам 3–5). Лексический компонент даёт "
             "опору на точные подстроки, недоступную семантике: номера пунктов, сроки, коды.")
    add_body(doc,
             "Переранжирование — двухэтапная схема: dense берёт candidate_N = 12 кандидатов, "
             "второй этап переранжирует их комбинацией 0.7·dense_score + 0.3·(доля общих "
             "терминов вопроса и фрагмента). Это лёгкий и прозрачный реранкер на CPU, а НЕ "
             "нейросетевой cross-encoder; называть его cross-encoder было бы неверно.")
    add_body(doc,
             f"Критически важная величина — Hit@candidate_N. При N = {candidate.get('candidate_n', '—')} "
             f"он равен {fmt(candidate.get('hit_at_candidate_n'))}. Это потолок: если нужного "
             "документа нет среди 12 кандидатов первого этапа, никакое переранжирование его не "
             "вернёт. Поэтому прирост MRR у reranker нельзя записывать как улучшение поиска в "
             "целом — улучшается только порядок внутри уже найденного набора.")

    add_figure(doc,
               os.path.join(FIGURES_DIR, "quality_vs_context.png"),
               "Рисунок 2 — Качество поиска (Hit@k) и объём передаваемого контекста "
               "для всех конфигураций")

    # 8. Качество генерации
    add_heading(doc, "8. Качество генерации для трёх конфигураций")
    add_body(doc,
             "Поисковые метрики не отвечают на вопрос, стал ли ответ модели лучше. Для трёх "
             "конфигураций (базовая, лучшая по поиску — hybrid, компромиссная по объёму "
             "контекста — k=2) выполняется полный RAG-цикл на 10 отвечаемых и 5 неотвечаемых "
             "вопросах; системная инструкция и температура одинаковы для всех конфигураций, "
             "чтобы сравнивать именно влияние поиска.")
    if generation:
        gen_rows = []
        for name, s in generation.items():
            gen_rows.append([
                name, f"{s.get('n_answerable', '—')} + {s.get('n_not_answerable', '—')}",
                fmt(s.get("avg_correctness_0_2"), 2), fmt(s.get("grounded_rate")),
                fmt(s.get("citation_ok_rate")), fmt(s.get("correct_refusal_rate")),
                fmt(s.get("avg_context_chars"), 0), fmt(s.get("avg_latency_s"), 2),
            ])
        add_table(doc, ["Конфигурация", "Ответов", "Correctness 0-2", "Grounded",
                        "Ссылки", "Отказ", "Контекст, симв.", "Время, с"], gen_rows)
        add_body(doc,
                 "Correctness — средняя оценка модели-судьи по шкале 0–2; Grounded — доля "
                 "ответов, все существенные утверждения которых подтверждаются контекстом; "
                 "Ссылки — доля ответов, где все метки [S#] реально были в контексте; Отказ — "
                 "доля корректных отказов на неотвечаемых вопросах. Оценка судьи не заменяет "
                 "экспертную разметку и приводится как наблюдаемый признак, а не как истина.")
    else:
        add_body(doc, "Результаты шага 8 отсутствуют: не выполнен evaluate_answers.py.")

    # 9. Разбор ошибок
    add_heading(doc, "9. Разбор ошибок")
    add_body(doc,
             "Разбор строится по фактическим трассам results/search_runs.jsonl: для каждого "
             "вопроса сохранены найденные фрагменты, их doc_id и косинусный score. Ниже — "
             "случаи, автоматически отобранные скриптом error_analysis.py с указанием "
             "ответственного этапа.")
    if errors:
        for case in errors:
            add_body(doc, f"Случай: {case['type']} — вопрос {case['question_id']} "
                          f"«{case['question']}».")
            lines = [
                f"  эталон: {', '.join(case['gold_doc_ids']) or '—'}; recall = {case['recall']}"
            ]
            for r in case["retrieved"]:
                lines.append(f"  {r['rank']}. {r['chunk_id']} (doc={r['doc_id']}, "
                             f"score={r['score']})")
            add_code(doc, "\n".join(lines))
            add_body(doc, case["explanation"])
        if len(errors) >= 2:
            add_body(doc,
                     "Оба случая важны как разные классы ошибок: первый — retrieval не нашёл "
                     "нужный документ (лечится на этапе поиска), второй — документ найден, но "
                     "фрагментация разорвала мысль (лечится на этапе разбиения). Ошибка "
                     "генерации при этом не притворяется ошибкой поиска и наоборот.")
    else:
        add_body(doc, "Автоматический отбор ошибок не выполнен.")

    # 10. Угрозы
    add_heading(doc, "10. Анализ угроз и реализованная мера защиты")
    add_table(doc, ["Угроза", "Пример", "Мера"], [
        ["Деградация при неверной настройке",
         "нужный фрагмент не попадает в контекст, система выглядит рабочей",
         "воспроизводимый стенд: фиксированный набор вопросов и детерминированные метрики"],
        ["Маскировка ошибки поиска оценкой генерации",
         "рост top-k выдают за улучшение ранжирования",
         "раздельные документные метрики + отдельный замер Hit@candidate_N"],
        ["Нечестная интерпретация reranker",
         "прирост MRR приписан всему поиску",
         "Hit@candidate_N фиксируется до переранжирования"],
        ["Невоспроизводимость",
         "иначе не отличить улучшение от шума", "фиксированные seed и полные трассы в JSONL"],
    ])
    add_body(doc,
             "Выбранная угроза — деградация качества при неверной настройке поиска. Актив: "
             "достоверность ответа системы по базе знаний. Нарушитель в данном случае не "
             "внешний злоумышленник, а сам процесс разработки: конфигурация подобрана «на глаз», "
             "и ошибка не видна без измерений. Механизм защиты — воспроизводимый стенд и "
             "трассы, по которым ошибку можно локализовать до конкретного chunk_id и этапа "
             "(поиск или разбиение).")

    # 11. Вывод
    add_heading(doc, "11. Вывод")
    base = by_id.get("base_dense_600_100_k4", {})
    add_body(doc,
             f"Стенд собран и воспроизводим без обращения к генеративной модели: 8 документов → "
             f"конфигурации разбиения и поиска → документные метрики Hit@k, Recall@k, MRR. "
             f"Базовая конфигурация (600/100/dense/k=4): Hit@4 = {fnum(base, 'hit_at_k')}, "
             f"Recall@4 = {fnum(base, 'doc_recall_at_k')}, MRR = {fnum(base, 'mrr_at_k')}. "
             f"Главные выводы: (1) на этом корпусе качество определяется согласованностью "
             f"разбиения с логической структурой документа, а не отдельным «оптимальным» "
             f"chunk_size; (2) рост top-k даёт дешёвый прирост Hit@k ценой линейного роста "
             f"контекста, и путать это с улучшением ранжирования нельзя; (3) гибридный поиск и "
             f"переранжирование полезны, но их потолок зафиксирован Hit@candidate_N первого "
             f"этапа; (4) ошибки необходимо относить к этапу — поиску, разбиению или генерации, "
             f"и только тогда исправление будет адресным.")
    if generation and all((s.get("avg_correctness_0_2") or 0) >= 2.0
                          for s in generation.values()):
        add_body(doc,
                 "Отдельно фиксируется ограничение оценки генерации: все три сравниваемые "
                 "конфигурации получили одинаковый максимальный балл 2.00 и grounded = 1.000, "
                 "поэтому модель-судья на этом наборе не различает конфигурации по качеству "
                 "текста ответа — различия проявляются только в объёме контекста "
                 f"(от {min(s['avg_context_chars'] for s in generation.values()):.0f} до "
                 f"{max(s['avg_context_chars'] for s in generation.values()):.0f} симв.) и в "
                 "задержке. Это свойство контрольного набора (вопросы простые и полностью "
                 "покрываются базовой конфигурацией), а не доказательство эквивалентности "
                 "конфигураций: чтобы разделить их по качеству ответа, нужен более трудный "
                 "набор с противоречивыми и многошаговыми вопросами.")

    # 12. Контрольные вопросы
    add_heading(doc, "12. Ответы на контрольные вопросы")
    qa = [
        ("Почему при сравнении конфигураций нельзя использовать идентификаторы фрагментов?",
         "Потому что при смене chunk_size и overlap фрагменты перерезаются иначе, и метрика "
         "Hit@k по chunk_id сравнивала бы разные объекты. Эталон задан документами, поэтому "
         "метрики считаются по устойчивому doc_id и корректны при любом разбиении."),
        ("Почему эксперименты необходимо менять по одному фактору?",
         "Если менять chunk_size и top-k одновременно, прирост нельзя приписать конкретному "
         "параметру. Серия «одна базовая конфигурация + один изменённый фактор» делает эффект "
         "атрибутируемым."),
        ("Как размер фрагмента влияет на качество поиска и ответа?",
         "Мелкий фрагмент повышает точность совпадения по конкретному утверждению, но рвёт "
         "логику документа и увеличивает число фрагментов и объём индекса; крупный сохраняет "
         "связный контекст, но размывает эмбеддинг и увеличивает переданный в модель текст."),
        ("Зачем нужно перекрытие фрагментов?",
         "Перекрытие страхует от разрезания факта границей окна: важное предложение попадает "
         "целиком хотя бы в один фрагмент. Цена — дублирование текста и рост стоимости "
         "эмбеддингов и контекста."),
        ("Почему увеличение top-k не равно улучшению поиска?",
         "Часть прироста Hit@k объясняется просто передачей большего числа кандидатов, а не "
         "лучшим ранжированием. Одновременно растёт контекст, задержка и стоимость, поэтому "
         "рост top-k — компромисс, а не бесплатное улучшение."),
        ("Что такое Reciprocal Rank Fusion и зачем он нужен?",
         "RRF — метод слияния нескольких ранжированных списков: Score(d) = Σ 1/(c + rank_d(d)). "
         "Он объединяет плотный и лексический поиск без калибровки разных шкал score, "
         "опираясь только на позиции в списках."),
        ("В каких случаях лексический поиск даёт выигрыш поверх семантического?",
         "Когда важен точный текст, которого не передаёт эмбеддинг: номера пунктов, коды, "
         "числовые сроки и аббревиатуры. Семантика ловит смысл, но может «проскользнуть» мимо "
         "редкой подстроки."),
        ("Что такое cross-encoder reranker и чем он отличается от реализованного?",
         "Cross-encoder оценивает пару (вопрос, фрагмент) совместно нейросетевой моделью и "
         "даёт более точный score, но дороже. В работе реализован лёгкий линейный реранкер на "
         "CPU (dense score + перекрытие терминов), и это честно указано: называть его "
         "cross-encoder нельзя."),
        ("Что такое Hit@candidate_N и почему его фиксируют до переранжирования?",
         "Это доля вопросов, где эталонный документ попал в первые N кандидатов первого этапа. "
         "Reranker может только переставить уже найденные документы, поэтому Hit@candidate_N — "
         "потолок: если документа нет среди кандидатов, переранжирование его не вернёт."),
        ("Почему качество генерации оценивают отдельно от качества поиска?",
         "Неверный ответ может возникать на разных слоях: ретривер не нашёл фрагмент, нашёл, "
         "но модель его проигнорировала, либо модель отказалась отвечать при достаточном "
         "контексте. Раздельные метрики позволяют локализовать причину."),
        ("Какие метрики поиска использовались и как они считаются?",
         "Hit@k — попал ли хотя бы один эталонный документ в top-k; Recall@k — доля эталонных "
         "документов в top-k; MRR — единица, делённая на позицию первого эталонного документа. "
         "Все на уровне документов."),
        ("Что важно зафиксировать, чтобы результаты эксперимента были воспроизводимы?",
         "Версии модели эмбеддингов и параметры разбиения, seed, набор вопросов и эталонные "
         "документы, а также полные трассы выдачи (chunk_id, doc_id, score) на каждый вопрос — "
         "без этого метрику нельзя перепроверить."),
    ]
    for question, answer in qa:
        p = doc.add_paragraph()
        run = p.add_run(question)
        run.font.name = "Times New Roman"
        run.font.size = BODY_PT
        run.font.bold = True
        add_body(doc, answer)

    doc.core_properties.author = STUDENT
    doc.save(OUT_PATH)
    print(f"Отчёт сохранён: {OUT_PATH}")


if __name__ == "__main__":
    build_report()
