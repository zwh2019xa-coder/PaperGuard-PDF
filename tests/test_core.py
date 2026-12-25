"""Offline tests for Windows. No login, PDF corpus or cloud usage."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'app'))
import journal
import parallel
import scientific as science


class Core(unittest.TestCase):
    def test_numbers_and_units(self):
        self.assertTrue(science.scientific_issues('Dose 25 mg', '剂量 52 mg'))
        self.assertTrue(science.scientific_issues('Dose 25 mg', '剂量 25 kg'))
        self.assertFalse(science.scientific_issues('Dose 25 mg', '剂量 25 mg'))

    def test_arrows_and_confidence(self):
        self.assertTrue(science.scientific_issues('A → B', 'A ← B'))
        self.assertTrue(science.scientific_issues('n ≥ 30', 'n ≤ 30'))

    def test_marker_collision(self):
        text = '{v701} measured −12.5 mg and AB-12345.'
        masked, fields = science.protect(text, force=True)
        self.assertTrue(fields)
        self.assertNotIn('{v701}', fields)
        self.assertEqual(text, science.expand(masked, fields))

    def test_dimensions(self):
        self.assertIn('2D', science.atomic_tokens('数组2D测试'))

    def test_inline_identifiers(self):
        import reading
        def line(word, y, flags=8):
            return dict(bbox=(10, y, 100, y+9), spans=[dict(
                text=word, size=10, flags=flags, font="Example", origin=(10,y+8))])
        self.assertEqual(reading.prose([line('pkg.',0),line('method',12)]),'pkg.method')
        rows=[line('tensor',0),line('lib',12)]
        self.assertEqual(reading.prose(rows, {'tensorlib'}),'tensorlib')
        self.assertEqual(reading.prose(rows, set()),'tensor lib')
        self.assertEqual(reading.prose([line('two',0,0),line('words',12,0)]),'two words')

    def test_headings(self):
        for heading in ['References', '4. Bibliography', 'LITERATURE CITED']:
            self.assertRegex(heading, journal.REF)
        self.assertNotRegex('References to earlier work appear here.', journal.REF)

    def test_reproducible_batches(self):
        labels = [f'label {i}' for i in range(500)]
        groups = parallel.plan(labels)
        self.assertEqual(groups, parallel.plan(labels[::-1]))
        self.assertCountEqual(labels, [x for group in groups for x in group])
        self.assertLessEqual(max(map(len, groups)), 92)

    def test_cache_only_scheduler(self):
        class Cache:
            def get(self, batch):
                return ['已缓存']
        info = {'calls': []}
        def fail(*args):
            self.fail('Unexpected inference')
        def noop(*args):
            pass
        result = parallel.schedule([['cached']], 'auto', fail, noop, Cache(),
                                   True, info, noop, noop, memory=lambda: 340)
        self.assertEqual(result, {'cached': '已缓存'})
        self.assertEqual(info['calls'], [])
        self.assertEqual(info['parallel_changes'][0]['limit'], 1)


if __name__ == '__main__':
    unittest.main()
