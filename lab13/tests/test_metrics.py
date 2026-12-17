import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from metrics import summarize, grouped


def row(status='ok', **changes):
    return dict(query_id='N01', intent='брендовый', system='test', run='1',
                status=status, brand_mentioned=1, brand_cited=0,
                claims_true=2, claims_false=1, claims_unknown=1, **changes)


class MetricsTests(unittest.TestCase):
    def test_unavailable_is_not_missing_mention(self):
        result = summarize([row(), row('unavailable')])
        self.assertEqual(result['mention_rate'], 100)
        self.assertEqual(result['completion'], 50)

    def test_zero_denominators(self):
        result = summarize([row('unavailable')])
        self.assertEqual(result['mention_rate'], 'н/д')
        self.assertEqual(result['verified_claims'], 'н/д')

    def test_unknown_claims_in_denominator(self):
        result = summarize([row()])
        self.assertEqual(result['verified_claims'], 50)
        self.assertEqual(result['false_claims'], 25)

    def test_review_not_success(self):
        self.assertEqual(summarize([row('needs_review')])['successful'], 0)

    def test_groups_separate_brand(self):
        groups = grouped([row()])
        self.assertEqual({r['group'] for r in groups}, {'все', 'брендовый'})


if __name__ == '__main__':
    unittest.main()
