"""Comparison tests for synthetic fingerprints and manifest entries."""
import hashlib
import json
from pathlib import Path
import random
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import patch


SCRIPT_DIR = Path(__file__).resolve().parents[1] / "skills" / "mirroredrelease" / "scripts"
sys.path.insert(0, str(SCRIPT_DIR))
import mirroredrelease as mr  # noqa: E402


def entry(path="widget", data=b"widget-v1\n", mode=0o644):
    return {
        "path": path, "size": len(data), "mode": mode,
        "sha256": hashlib.sha256(data).hexdigest(),
    }


class CompareTests(unittest.TestCase):
    def test_identical_nested_and_zero_byte_files(self):
        entries = [entry("nested/widget"), entry("empty", b"")]
        self.assertEqual(mr.compare_entries(entries, entries[::-1]), ({
            "schema_version": 1,
            "status": "IDENTICAL",
            "summary": {
                "files_a": 2, "files_b": 2, "bytes_a": 10, "bytes_b": 10,
                "paired_paths": 2,
                "counts": {
                    "MISSING_A": 0, "MISSING_B": 0, "SIZE_MISMATCH": 0,
                    "CONTENT_MISMATCH": 0, "MODE_MISMATCH": 0,
                },
            },
            "mismatches": [],
            "error": None,
        }, 0))

    def test_missing_from_each_side(self):
        report, code = mr.compare_entries([entry("a-only")], [entry("b-only")])
        self.assertEqual(code, 2)
        self.assertEqual(report["status"], "MISMATCH")
        self.assertEqual(report["summary"]["paired_paths"], 0)
        self.assertEqual(report["mismatches"], [
            {"path": "a-only", "type": "MISSING_B"},
            {"path": "b-only", "type": "MISSING_A"},
        ])

    def test_same_size_content_drift(self):
        a, b = entry(), entry(data=b"widget-v2\n")
        report, code = mr.compare_entries([a], [b])
        self.assertEqual(code, 3)
        self.assertEqual(report["mismatches"], [{
            "path": "widget", "type": "CONTENT_MISMATCH",
            "a": a["sha256"], "b": b["sha256"],
        }])

    def test_size_only_drift(self):
        a = entry()
        b = {**a, "size": 12}  # A structurally valid manifest can declare this size.
        report, code = mr.compare_entries([a], [b])
        self.assertEqual(code, 3)
        self.assertEqual(report["mismatches"], [
            {"path": "widget", "type": "SIZE_MISMATCH", "a": 10, "b": 12},
        ])

    def test_mode_only_drift(self):
        report, code = mr.compare_entries([entry()], [entry(mode=0o755)])
        self.assertEqual(code, 5)
        self.assertEqual(report["mismatches"], [
            {"path": "widget", "type": "MODE_MISMATCH", "a": 0o644, "b": 0o755},
        ])

    def test_content_and_size_take_precedence_over_mode(self):
        report, code = mr.compare_entries([entry()], [entry(data=b"new", mode=0o755)])
        self.assertEqual(code, 3)
        self.assertEqual([f["type"] for f in report["mismatches"]], [
            "CONTENT_MISMATCH", "MODE_MISMATCH", "SIZE_MISMATCH",
        ])

    def test_mixed_findings_keep_all_results_and_return_lowest_code(self):
        a = [entry("z-only", b"1"), entry("a-paired")]
        b = [entry("a-paired", b"new", 0o755), entry("y-only", b"456")]
        report, code = mr.compare_entries(a, b)
        self.assertEqual(code, 2)
        self.assertEqual(report["summary"], {
            "files_a": 2, "files_b": 2, "bytes_a": 11, "bytes_b": 6,
            "paired_paths": 1,
            "counts": {
                "MISSING_A": 1, "MISSING_B": 1, "SIZE_MISMATCH": 1,
                "CONTENT_MISMATCH": 1, "MODE_MISMATCH": 1,
            },
        })
        self.assertEqual([(f["path"], f["type"]) for f in report["mismatches"]], [
            ("a-paired", "CONTENT_MISMATCH"), ("a-paired", "MODE_MISMATCH"),
            ("a-paired", "SIZE_MISMATCH"), ("y-only", "MISSING_A"),
            ("z-only", "MISSING_B"),
        ])

    def test_exact_path_spelling_and_utf8_order(self):
        a = [entry("\u00e9"), entry("Z")]
        b = [entry("z"), entry("e\u0301")]
        report, code = mr.compare_entries(a, b)
        self.assertEqual(code, 2)
        self.assertEqual([f["path"] for f in report["mismatches"]], [
            "Z", "e\u0301", "z", "\u00e9",
        ])

    def test_report_writes_bounded_chunks_for_long_escaped_paths(self):
        prefix = "/".join(["\U0001f600" * 60] * 16)
        paths = [f"{prefix}/{index:03d}" for index in range(40)]
        report, code = mr.compare_entries(
            [entry(path, b"one", 0o644) for path in paths],
            [entry(path, b"two!", 0o600) for path in paths],
        )
        self.assertEqual(code, 3)

        class Sink:
            def write(self, chunk):
                self_case.assertLess(len(chunk), 12_500)
                written.extend(chunk)
                return len(chunk)

            def flush(self):
                pass

        self_case = self
        for output in ("text", "json"):
            with self.subTest(output=output):
                written = bytearray()
                with (
                    patch.object(mr, "_verify", return_value=(report, code)),
                    patch.object(mr.sys, "stdout", SimpleNamespace(buffer=Sink())),
                ):
                    self.assertEqual(mr.main(["demo", "--output", output]), code)
                if output == "json":
                    self.assertEqual(bytes(written), mr._json_bytes(report))
                else:
                    self.assertEqual(written.count(b"\n"), 9 + 3 * len(paths))
                    self.assertIn(br"\ud83d\ude00", written)

    def test_manifest_as_side_b(self):
        a = [entry("live-only"), entry("shared")]
        document = {
            "version": 1, "hash_algorithm": "sha256",
            "entries": [entry("manifest-only"), entry("shared")],
        }
        b = mr.parse_manifest(json.dumps(document).encode("utf-8"))
        report, code = mr.compare_entries(a, b)
        self.assertEqual(code, 2)
        self.assertEqual(report["summary"]["paired_paths"], 1)
        self.assertEqual(report["mismatches"], [
            {"path": "live-only", "type": "MISSING_B"},
            {"path": "manifest-only", "type": "MISSING_A"},
        ])

    def test_seeded_parity_and_report_stability_under_shuffled_input(self):
        rng = random.Random(9874)
        a = [entry(f"assets/{i}", rng.randbytes(i)) for i in range(24)]
        b = a[:]
        rng.shuffle(b)
        self.assertEqual(mr.compare_entries(a, b)[1], 0)
        b.pop()
        b.append(entry("extra"))
        expected = mr.compare_entries(a, b)
        self.assertEqual(expected[1], 2)
        for _ in range(5):
            rng.shuffle(a)
            rng.shuffle(b)
            self.assertEqual(mr.compare_entries(a, b), expected)

    def test_operand_swap_reverses_details_and_totals(self):
        a = [entry("a-only"), entry("shared")]
        b = [entry("b-only"), entry("extra"), entry("shared", b"v2", 0o755)]
        forward, code = mr.compare_entries(a, b)
        reverse, reverse_code = mr.compare_entries(b, a)
        self.assertEqual(reverse_code, code)
        self.assertEqual(reverse["status"], forward["status"])
        summary = forward["summary"]
        self.assertEqual(reverse["summary"], {
            "files_a": summary["files_b"], "files_b": summary["files_a"],
            "bytes_a": summary["bytes_b"], "bytes_b": summary["bytes_a"],
            "paired_paths": summary["paired_paths"],
            "counts": {
                **summary["counts"],
                "MISSING_A": summary["counts"]["MISSING_B"],
                "MISSING_B": summary["counts"]["MISSING_A"],
            },
        })
        self.assertEqual(reverse["mismatches"], [
            {"path": "a-only", "type": "MISSING_A"},
            {"path": "b-only", "type": "MISSING_B"},
            {"path": "extra", "type": "MISSING_B"},
            *[
                {**finding, "a": finding["b"], "b": finding["a"]}
                for finding in forward["mismatches"]
                if finding["path"] == "shared"
            ],
        ])


if __name__ == "__main__":
    unittest.main()
