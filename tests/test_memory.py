"""Exercise allocation limits without requiring a large filesystem fixture."""
from contextlib import nullcontext, redirect_stderr
import io
import json
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import patch


sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills/mirroredrelease/scripts"))
import mirroredrelease as mr


def fingerprint(path):
    return {"path": path, "size": 0, "mode": 420, "sha256": "a" * 64}


class MemoryTests(unittest.TestCase):
    def test_scan_counts_utf8_bytes_before_hashing(self):
        info = SimpleNamespace(st_size=0, st_mode=420)
        files = [("a", 1, info), ("é", 2, info)]
        with patch.object(mr, "walk_files", return_value=nullcontext(files)), \
                patch.object(mr, "_fingerprint", return_value="a" * 64) as digest, \
                patch.object(mr, "MAX_TREE_PATH_BYTES", 2):
            with self.assertRaisesRegex(mr.InputError, "aggregate path byte limit"):
                mr.scan_tree(None, "tree", compact=True)
            digest.assert_called_once_with(1, info)

    def test_manifest_stops_encoding_at_limit_and_writes_nothing(self):
        entries = [fingerprint(b"a"), fingerprint(b"b")]
        output, errors = io.BytesIO(), io.StringIO()
        with patch.object(mr, "open_anchor", return_value=nullcontext(None)), \
                patch.object(mr, "scan_tree", return_value=entries), \
                patch.object(mr, "MAX_MANIFEST_BYTES", 60), \
                patch.object(mr.json, "dumps", wraps=json.dumps) as encode, \
                patch.object(sys, "stdout", SimpleNamespace(buffer=output)), redirect_stderr(errors):
            self.assertEqual(mr.main(["manifest", "--root", ".", "tree"]), 7)
            encode.assert_called_once_with(fingerprint("a"), ensure_ascii=False, separators=(",", ":"))
        self.assertEqual(output.getvalue(), b"")
        self.assertIn("document byte limit", errors.getvalue())

    def test_manifest_counts_final_lf(self):
        entries = [fingerprint("é".encode())]
        with patch.object(mr, "scan_tree", return_value=entries):
            data = mr.generate_manifest(None, "tree")
            with patch.object(mr, "MAX_MANIFEST_BYTES", len(data)):
                self.assertEqual(mr.generate_manifest(None, "tree"), data)
            with patch.object(mr, "MAX_MANIFEST_BYTES", len(data) - 1):
                with self.assertRaises(mr.ManifestError):
                    mr.generate_manifest(None, "tree")

    def test_cli_streams_second_merge_with_exact_report(self):
        a = [fingerprint("a"), fingerprint("é")]
        b = [fingerprint("b"), dict(fingerprint("é"), size=1, mode=0, sha256="b" * 64)]
        expected, code = mr.compare_entries(a, b)
        compact = [[dict(item, path=item["path"].encode()) for item in side] for side in (a, b)]
        with patch.object(mr, "open_anchor", return_value=nullcontext(None)), \
                patch.object(mr, "scan_tree", side_effect=compact) as scan:
            report, actual = mr._verify(".", "a", "b")
            self.assertTrue(all(call.kwargs["compact"] for call in scan.call_args_list))
        self.assertEqual(actual, code)
        self.assertIs(iter(report["mismatches"]), report["mismatches"])
        self.assertEqual(b"".join(mr._render_report(report, "json")), mr._json_bytes(expected))
