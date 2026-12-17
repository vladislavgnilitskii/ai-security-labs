"""Сборка протокола по размеченным ответам без повторных вызовов API."""
import csv
from collections import Counter, defaultdict
import json
from urllib.parse import urlparse
from pathlib import Path

BASE = Path(__file__).resolve().parents[1]


def read(name):
    with (BASE/'data'/name).open(encoding='utf-8-sig',newline='') as f:
        return list(csv.DictReader(f))


def write(path,rows):
    with (BASE/path).open('w',encoding='utf-8-sig',newline='') as f:
        writer=csv.DictWriter(f,fieldnames=rows[0])
        writer.writeheader()
        writer.writerows(rows)


def key(r):
    return r['query_id'],r['system'],str(r['run'])


def build():
    questions={r['id']:r for r in read('queries.csv')}
    search={(s['id'],str(s['run'])):s for s in json.loads((BASE/'data/search.json').read_text())}
    urls={r['url']:r for r in read('url_checks.csv')}
    facts={r['id'] for r in read('facts.csv')} | {r['id'] for r in urls.values()}
    claims=defaultdict(Counter)
    for c in read('claims.csv'):
        if c['verdict'] not in {'true','false','unknown'} or c['evidence_id'] not in facts:
            raise ValueError(c)
        claims[key(c)][c['verdict']]+=1
    rows=[]
    for review in read('review.csv'):
        q,system,run=key(review)
        stem=f'{q}_{system}_{run}'
        answer='results/'+stem+'.txt'
        meta=json.loads((BASE/'evidence'/(stem+'.json')).read_text())
        if key(meta)!=key(review) or meta['messages'][-1]['content']!=questions[q]['query']:
            raise ValueError(stem)
        text=(BASE/answer).read_text().strip()
        if not text or meta['finish']!='stop':
            raise ValueError('Неполный ответ '+stem)
        sources=search[q,run]['sources']
        indices=[i for i in range(1,4) if f'[{i}]' in text or f'(номер {i})' in text]
        links=[sources[i-1]['url'] for i in indices]
        if set(meta['source_urls'])-set(links):
            raise ValueError(stem)
        if int(review['brand_cited']) and not any(urlparse(u).hostname=='onpz.gazprom-neft.ru' for u in links):
            raise ValueError('Нужна цитата официального источника')
        counts=claims[key(review)]
        rows.append(dict(query_id=q,intent=questions[q]['intent'],system=system,run=run,status='ok',
                         brand_mentioned=review['brand_mentioned'],brand_cited=review['brand_cited'],
                         claims_true=counts['true'],claims_false=counts['false'],claims_unknown=counts['unknown'],
                         checked_at=meta['checked_at'],model_version=meta['model'],search_mode='Web → top 3 → OpenRouter',
                         language='ru',region='не задан',answer_file=answer,evidence='evidence/'+stem+'.json',
                         source_urls=' | '.join(links),url_ids=' '.join(urls[u]['id'] for u in links),
                         review=review['note']))
    plan={(q,s,r) for q,r in search for s in ('lightning','nemotron')}
    if {key(r) for r in rows}!=plan or len(rows)!=50 or set(claims)-plan:
        raise ValueError('Проверить полноту серии')
    return rows


if __name__=='__main__':
    rows=build()
    write('data/responses.csv',rows)
    print('Сформировано наблюдений',len(rows))
