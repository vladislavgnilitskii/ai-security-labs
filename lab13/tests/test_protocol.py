import csv
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from metrics import FIELDS, grouped, load_rows
from protocol import BASE, build


class ProtocolTest(unittest.TestCase):
    def setUp(self):
        temp=TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.file=Path(temp.name)/'input.csv'

    def test_missing_query_id(self):
        self.file.write_text(','.join(FIELDS[1:])+'\n')
        with self.assertRaisesRegex(ValueError,'столбцы'):
            load_rows(self.file)

    def test_duplicate(self):
        row='N01,брендовый,A,1,ok,1,1,2,0,0\n'
        self.file.write_text(','.join(FIELDS)+'\n'+row+row)
        with self.assertRaisesRegex(ValueError,'Дубликат'):
            load_rows(self.file)

    def test_example(self):
        self.file.write_text(','.join(FIELDS)+'\n'+
            'N01,брендовый,A,1,ok,1,1,2,0,0\nN02,брендовый,A,1,ok,1,0,1,1,0\n'
            'I01,информационный,A,1,ok,0,0,1,0,1\nN01,брендовый,B,1,ok,1,1,2,0,0\n'
            'N02,брендовый,B,1,ok,0,0,1,0,1\nI01,информационный,B,1,unavailable,,,,,\n')
        totals=[r for r in grouped(load_rows(self.file)) if r['group']=='все']
        self.assertEqual([r['successful'] for r in totals],[3,2])

    def test_full_series(self):
        rows=build()
        self.assertEqual(len(rows),50)
        self.assertEqual(sum(r['claims_true']+r['claims_false']+r['claims_unknown'] for r in rows),67)
        totals=[r for r in grouped(load_rows(BASE/'data/responses.csv')) if r['group']=='все']
        self.assertEqual([r['mention_rate'] for r in totals],[36,28])
