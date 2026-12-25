"""Run via Start.ps1. Offline, synthetic input only. No account or real CLI."""
import hashlib
import json
import re
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / 'app'))
import translate as pg
import pymupdf
import parallel
import segments

TITLE = 'A small study of light'
BODY = 'The samples may respond to blue light. More evidence is needed.'
SAMPLE = {TITLE: '一项关于光的小型研究', BODY: '样品可能对蓝光产生反应。仍需更多证据。'}


def sample(path):
    if path.exists():
        raise FileExistsError('Refusing to replace existing sample')
    with pymupdf.open() as doc:
        page = doc.new_page(width=460, height=560)
        page.insert_text((42, 68), TITLE, fontsize=19)
        page.insert_text((42, 113), BODY, fontsize=11)
        doc.save(path)


class WindowsTests(unittest.TestCase):
    def test_checkpoint(self):
        with tempfile.TemporaryDirectory(dir=pg.ROOT) as td:
            cache = parallel.Checkpoints(Path(td), 'fake')
            cache.save(['test'], ['蓝光'])
            self.assertEqual(cache.get(['test']), ['蓝光'])
            self.assertNotIn('蓝光'.encode(), cache.path(['test']).read_bytes())
            self.assertIsNone(cache.get(['other']))

    def test_catalog(self):
        self.assertTrue(pg.valid_model('model-x.2'))
        for value in ('--option', 'bad id', 'a"b', 'model\ntest'):
            self.assertFalse(pg.valid_model(value))

    def test_table(self):
        self.assertEqual(segments.local_label('Median'), '中位数')
        self.assertFalse(segments.local_label('Median times did not change.'))

    def test_shape(self):
        with self.assertRaises(pg.InvalidSegments):
            pg.validate(['a', 'b'], ['a'])

    def test_no_account_in_cache_only(self):
        with self.assertRaises(ValueError):
            pg.run(None, None, 'demo', 'low', '1', True, cache_only=True)


def smoke():
    def fixture(cli, batch, metrics, *args):
        metrics['submitted'] = False
        result = []
        for item in batch:
            text = item
            for src, zh in SAMPLE.items():
                text = text.replace(src, zh)
            if text == item:
                raise AssertionError('Unexpected synthetic segment: ' + repr(item))
            result.append(text)
        return result

    def forbidden(*a, **kw):
        raise AssertionError('Unexpected model invocation')

    with tempfile.TemporaryDirectory(dir=pg.ROOT) as td:
        source = Path(td) / 'example.pdf'
        sample(source)
        original = hashlib.sha256(source.read_bytes()).digest()
        runs_before = set((pg.ROOT / 'output').glob('example_*'))
        args = (source, None, 'fixture', 'low', '1')
        with patch.object(pg, 'login', return_value=None), \
             patch.object(pg, 'quota', return_value=None), \
             patch.object(pg, 'inference', side_effect=fixture) as fake:
            pg.run(*args, fresh=True)
            if not fake.called:
                raise AssertionError('Missing fixture call')
        with patch.object(pg, 'login', side_effect=forbidden), \
             patch.object(pg, 'quota', side_effect=forbidden), \
             patch.object(pg, 'inference', side_effect=forbidden):
            pg.run(*args, fresh=False, cache_only=True)
        assert hashlib.sha256(source.read_bytes()).digest() == original
        runs = sorted(set((pg.ROOT / 'output').glob('example_*')) - runs_before)
        assert len(runs) == 2
        for folder in runs:
            usage = json.loads((folder / 'usage.json').read_text('utf8'))
            assert usage['status'] == 'complete' and (folder/'质检报告.txt').is_file()
            if folder == runs[-1]:
                assert usage['cache_only'] and not usage['calls']
            for kind in ('mono', 'dual'):
                with pymupdf.open(folder / f'example.zh-CN.{kind}.pdf') as out:
                    assert len(out) == 1
                    text = re.sub(r'\s', '', out[0].get_text())
                    assert '蓝光' in text, text
                    if kind == 'dual':
                        assert 'bluelight' in text, text
        print('PASS: synthetic translation, protected original, both PDFs, report, cache-only replay')


if __name__ == '__main__':
    mode = sys.argv[1]
    if mode == 'smoke':
        smoke()
    elif mode == 'preview':
        path = pg.ROOT / 'example.pdf'
        if not path.exists():
            sample(path)
    elif mode == 'unit':
        sys.path.insert(0, str(HERE))
        import test_core
        suite = unittest.TestSuite(unittest.defaultTestLoader.loadTestsFromModule(m)
                                  for m in [test_core, sys.modules[__name__]])
        if not unittest.TextTestRunner(verbosity=2).run(suite).wasSuccessful():
            sys.exit(1)
    else:
        raise ValueError(mode)
