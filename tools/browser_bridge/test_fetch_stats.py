import io
import json
import os
import tempfile
import unittest

import fetch_stats as fs


class FetchStatsTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def test_backfill_reads_dated_logs_and_rolls_past_midnight(self):
        with open(os.path.join(self.tmp.name, 'daemon-2026-12-01-2300.log'), 'w') as f:
            f.write('23:59:58 download_fs: w1 saved image 5 (3:1:A) by fetch, 100 bytes\n'
                    '00:00:03 download_fs: fetch failed for w1 image 6: Tool failed: Error: image service '
                    'returned 200 text/html [<title>Pardon Our Interruption</title>]\n'
                    '00:00:09 download_fs: fetch failed for w1 image 7: Tool failed: Error: image service returned 200 text/html\n')
        recs = fs.backfill(self.tmp.name)
        self.assertEqual([r['outcome'] for r in recs], ['ok', 'blocked', 'html reply'])
        self.assertEqual([r['ts'][:10] for r in recs], ['2026-12-01', '2026-12-02', '2026-12-02'])

    def test_report_counts_fetches_before_a_block(self):
        recs = [{'t': 1000 + 30 * i, 'path': '/download_fs', 'site': 'familysearch', 'agent': 'w',
                 'outcome': 'ok', 'blocked': False} for i in range(10)]
        recs.append({'t': 1000 + 30 * 10, 'path': '/download_fs', 'site': 'familysearch', 'agent': 'w',
                     'outcome': 'blocked', 'blocked': True})
        out = io.StringIO()
        fs.report(recs, out=out)
        text = out.getvalue()
        self.assertIn('5/15/30/60 min 10/10/10/10', text)
        self.assertIn('no success since', text)

    def test_read_log_skips_bad_lines(self):
        p = os.path.join(self.tmp.name, 'fetch-log.jsonl')
        with open(p, 'w') as f:
            f.write(json.dumps({'t': 1, 'path': '/navigate'}) + '\nnot json\n')
        self.assertEqual(len(fs.read_log(p)), 1)


if __name__ == '__main__':
    unittest.main()
