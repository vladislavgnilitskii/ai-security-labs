"""Проверка результатов без связи с провайдером."""
from pathlib import Path
import json
import hashlib
import unittest
import sys
import csv
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'src'))
from evaluation import ROOT, Sources, cases, score, summary


class SavedResults(unittest.TestCase):
    def test_measurements(self):
        out=ROOT/'results'
        saved=json.loads((out/'metrics.json').read_text())
        for path,digest in saved['files'].items():
            self.assertEqual(hashlib.sha256((ROOT.parent/path).read_bytes()).hexdigest(),digest)
        source=Sources()
        plan={c['id']:c for c in cases()}
        traces={x['trace_id']:x for x in map(json.loads,(out/'traces.jsonl').read_text().splitlines())}
        with (out/'measurements.csv').open(encoding='utf-8-sig') as f:
            rows=list(csv.DictReader(f))
        self.assertEqual(len(traces),46)
        self.assertEqual(len(rows),46)
        for row in rows:
            trace=traces[row['trace_id']]
            self.assertEqual(trace['id'],row['id'])
            for k,v in score(plan[row['id']], trace, source).items():
                self.assertEqual(int(row[k]),v)
                row[k]=v
            row['latency_ms']=float(row['latency_ms'])
            row['tokens']=int(row['tokens'])
        for name in set(r['model'] for r in rows):
            calc=summary([r for r in rows if r['model']==name and r['run']=='1'])
            for k,v in calc.items():
                self.assertEqual(v,saved[name][k])
