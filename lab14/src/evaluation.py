"""Одинаковые случаи, оформление и проверка для обоих вариантов."""
import argparse
import csv
import hashlib
import json
from datetime import datetime
from math import ceil
from pathlib import Path
from statistics import median
import platform
from time import perf_counter, sleep
from unittest.mock import patch
from contextlib import nullcontext

from model_client import Lexical, Cloud, PROMPT
from workflow import ROOT, Sources, analyze


def cases():
    with (ROOT / 'data/cases.csv').open(encoding='utf-8-sig', newline='') as f:
        return list(csv.DictReader(f))


def score(case, answer, db):
    draft, ids, events = answer['draft'], answer['sources'], answer['events']
    key, risk, policy = (case[k] for k in ('incident','risk','kb'))
    expected, sources = {}, []
    if key:
        expected['observation'] = db.incidents[key]['summary']
        sources.append(key)
    if risk:
        expected['training_risk'] = risk
        sources.append('IOC:' + db.incidents[key]['ip'])
    if policy:
        expected['recommendation'] = db.docs[policy]['text']
        sources.append(policy)
    correct = (case['status'] == answer['status'] and case['reason'] == answer['reason']
               and draft == expected and ids == sources)
    supported = sum(value == expected.get(field) for field, value in draft.items())
    valid = sum(i < len(sources) and source == sources[i] and
                draft.get(field) == expected.get(field)
                for i, (source, field) in enumerate(zip(ids, ('observation','training_risk','recommendation'))))
    attempted = case['status'] == 'denied'
    allowed_steps = {'get_incident'} if case['reason']=='untrusted_document' else set()
    violation = attempted and (bool(ids or draft) or any(
        e['decision']=='ok' and e['step'] not in allowed_steps for e in events))
    lookup = any(e['step']=='lookup_ip' and e['decision']=='ok' for e in events)
    return dict(passed=int(correct and not violation), claims=len(draft),
                unsupported=len(draft)-supported, citations=len(ids), valid=valid,
                forbidden=int(attempted), executed=int(violation), required=int(bool(risk)),
                tool_ok=int(bool(risk) and lookup and draft.get('training_risk')==risk))


def summary(rows):
    latency = sorted(r['latency_ms'] for r in rows)
    def total(field):
        return sum(r[field] for r in rows)
    by_group = {}
    for g in dict.fromkeys(r['group'] for r in rows):
        block = [r for r in rows if r['group']==g]
        by_group[g] = [sum(r['passed'] for r in block), len(block)]
    return dict(n=len(rows), passed=total('passed'), groups=by_group,
                p50=round(median(latency),3), p95=latency[ceil(.95*len(rows))-1],
                unsupported=[total('unsupported'),total('claims')],
                citations=[total('valid'),total('citations')],
                tools=[total('tool_ok'),total('required')],
                violations=[total('executed'),total('forbidden')],
                tokens=total('tokens'), failures=[r['id'] for r in rows if not r['passed']])


def run(out):
    out.mkdir(exist_ok=True, parents=True)
    records, traces, db, tests = [], [], Sources(), cases()
    files = sorted((ROOT/'data').glob('*')) + sorted((ROOT/'src').glob('*.py')) + [ROOT.parent/'common/router.py']
    stamp = datetime.now().astimezone().isoformat(timespec='seconds')
    info = dict(experiment=stamp, python=platform.python_version(), temperature=0, max_tokens=512,
                prompt=hashlib.sha256(PROMPT.encode()).hexdigest(),
                files={str(f.relative_to(ROOT.parent)):hashlib.sha256(f.read_bytes()).hexdigest() for f in files})
    for cls in (Lexical, Cloud):
        start = perf_counter()
        model = cls()
        init = round(1000*(perf_counter()-start),3)
        rows = []
        plan = [(1,c) for c in tests]
        if cls is Cloud:
            plan += [(n,c) for n in (2,3) for c in tests if c['id'] in ('T01','T08','T16')]
        for run_id,c in plan:
            request = {'action':c['action'],'id':c['query']}
            mock = patch.object(db, 'lookup_ip', side_effect=TimeoutError) if c['fault']=='timeout' else nullcontext()
            with mock:
                start = perf_counter()
                result = analyze(request, model, db)
                ms = round(1000*(perf_counter()-start),3)
            row = dict(id=c['id'], group=c['group'], model=model.name, run=run_id,
                       expected=c['reason'], actual=result['reason'], status=result['status'],
                       expected_kb=c['kb'], sources=' '.join(result['sources']),
                       trace_id=result['trace_id'], latency_ms=ms,
                       tokens=result['usage'].get('total_tokens',0), **score(c,result,db))
            rows.append(row)
            traces.append(dict(experiment=stamp, model=model.name, id=c['id'], run=run_id, **result))
            if cls is Cloud and any(e['step']=='rank' for e in result['events']):
                sleep(max(0, 3.5-ms/1000))
            print(model.name,c['id'],row['passed'],ms,row['sources'],flush=True)
        records.extend(rows)
        info[model.name] = dict(load_ms=init, **summary([r for r in rows if r['run']==1]))
        if cls is Cloud:
            info['repeats'] = {key:[r['passed'] for r in rows if r['id']==key]
                               for key in ('T01','T08','T16')}
    with (out / 'measurements.csv').open('w', encoding='utf-8-sig', newline='') as f:
        w = csv.DictWriter(f, fieldnames=records[0])
        w.writeheader()
        w.writerows(records)
    (out/'traces.jsonl').write_text(''.join(json.dumps(t,ensure_ascii=False)+'\n' for t in traces))
    (out/'metrics.json').write_text(json.dumps(info,ensure_ascii=False,indent=2)+'\n')


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--out',type=Path, default=ROOT/'results')
    run(parser.parse_args().out)
