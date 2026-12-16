"""Case identity must survive persistence and replay."""
import unittest

from xprobe import corpus_from_json, corpus_to_json, merge_cases


class CorpusIdentity(unittest.TestCase):
    def test_replay(self):
        source = 'が か\u3099 👩‍💻\r\n{"v":1e0, "n":-0.0}\r\n'
        row = dict(id="wire", category="text", value=source, reason="exact")
        for lines in (True, False):
            wire = corpus_to_json([row, dict(reversed(row.items()))], jsonl=lines)
            restored, = corpus_from_json(wire, jsonl=lines)
            self.assertEqual(restored["value"].encode(), source.encode())
            self.assertEqual(corpus_to_json([restored], jsonl=lines), wire)

    def test_conflict_after_reload(self):
        for left, right in [(-0.0, 0.0), (1, True), (1, 1.0), (0, False)]:
            with self.subTest(left=left, right=right):
                row = dict(id="n", category="number", value=[{"n": left}], reason="exact")
                saved = corpus_to_json([row], jsonl=True)
                rows = corpus_from_json(saved, jsonl=True)
                with self.assertRaisesRegex(ValueError, "conflicting case id"):
                    merge_cases(rows, [dict(row, value=[{"n": right}])])
