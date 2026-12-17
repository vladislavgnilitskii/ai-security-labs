"""Сводка GEO по ручной разметке. Непроверенные ответы не считаются успехами."""
import argparse
import csv
from collections import defaultdict
from pathlib import Path

BASE = Path(__file__).resolve().parents[1]
FIELDS = ('query_id', 'intent', 'system', 'run', 'status', 'brand_mentioned',
          'brand_cited', 'claims_true', 'claims_false', 'claims_unknown')


def load_rows(filename):
    with open(filename, encoding='utf-8-sig', newline='') as source:
        reader = csv.DictReader(source)
        if not set(FIELDS) <= set(reader.fieldnames or []):
            raise ValueError('Отсутствуют обязательные столбцы')
        rows, keys = [], set()
        for row in reader:
            key = tuple(row[k] for k in ('query_id', 'system', 'run'))
            if key in keys:
                raise ValueError(f'Дубликат: {key}')
            keys.add(key)
            if row['status'] not in ('ok', 'error', 'unavailable', 'needs_review'):
                raise ValueError(f'Неизвестный статус: {key}')
            if row['status'] == 'ok':
                for field in FIELDS[5:]:
                    row[field] = int(row[field])
                    if row[field] < 0 or (field.startswith('brand_') and row[field] > 1):
                        raise ValueError(f'Некорректное значение {field}: {key}')
                if row['brand_cited'] and not row['brand_mentioned']:
                    raise ValueError(f'Цитата без упоминания: проверить {key}')
            rows.append(row)
    return rows


def percent(numerator, denominator):
    return round(100 * numerator / denominator, 2) if denominator else 'н/д'


def summarize(rows):
    ok = [r for r in rows if r['status'] == 'ok']
    true = sum(r['claims_true'] for r in ok)
    false = sum(r['claims_false'] for r in ok)
    unknown = sum(r['claims_unknown'] for r in ok)
    claims = true + false + unknown
    return dict(attempts=len(rows), successful=len(ok),
                errors=sum(r['status'] == 'error' for r in rows),
                unavailable=sum(r['status'] == 'unavailable' for r in rows),
                needs_review=sum(r['status'] == 'needs_review' for r in rows),
                mention_rate=percent(sum(r['brand_mentioned'] for r in ok), len(ok)),
                owned_citation_rate=percent(sum(r['brand_cited'] for r in ok), len(ok)),
                claims_checked=claims, claims_true=true, claims_false=false,
                claims_unknown=unknown, verified_claims=percent(true, claims),
                false_claims=percent(false, claims), completion=percent(len(ok), len(rows)))


def grouped(rows):
    groups = defaultdict(list)
    for row in rows:
        system = row['system']
        groups[(system, 'все')].append(row)
        groups[(system, row['intent'])].append(row)
        if row['intent'] != 'брендовый':
            groups[(system, 'небрендовые')].append(row)
            if row['query_id'] not in ('P02', 'P03'):
                groups[(system, 'небрендовые без подсказки')].append(row)
    return [dict(system=s, group=g, **summarize(rs)) for (s, g), rs in sorted(groups.items())]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--input', type=Path, default=BASE / 'data/responses.csv')
    parser.add_argument('--output', type=Path, default=BASE / 'results/summary.csv')
    args = parser.parse_args()
    summary = grouped(load_rows(args.input))
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open('w', encoding='utf-8-sig', newline='') as target:
        writer = csv.DictWriter(target, fieldnames=list(summary[0]))
        writer.writeheader()
        writer.writerows(summary)
    print(f'Сводка: {args.output}; групп: {len(summary)}')


if __name__ == '__main__':
    main()
