"""Manifest v1 tests using synthetic entries and temporary Linux workspaces."""
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock


SCRIPT_DIR = Path(__file__).resolve().parents[1] / "skills" / "mirroredrelease" / "scripts"
sys.path.insert(0, str(SCRIPT_DIR))
import mirroredrelease as mr  # noqa: E402


def entry(path="asset", **values):
    return {"path": path, "size": 0, "mode": 0o644, "sha256": "a" * 64, **values}


def manifest(*entries, **fields):
    document = {"version": 1, "hash_algorithm": "sha256", "entries": entries, **fields}
    return json.dumps(document).encode("utf-8")


class ManifestTests(unittest.TestCase):
    def test_valid_entries_preserve_spelling(self):
        entries = [entry("z"), entry("\u00e9/a"), entry("\u00e9/b")]
        self.assertEqual(mr.parse_manifest(manifest(*entries)), entries)

    def test_invalid_encoding_and_json(self):
        for data in (b"\xff", b"\xef\xbb\xbf{}", b"{", b"{} {}", b"[" * 2000 + b"]" * 2000):
            with self.subTest(size=len(data)), self.assertRaises(mr.ManifestError):
                mr.parse_manifest(data)

    def test_excessive_json_structure_is_rejected_before_decoding(self):
        shallow = b'{"version":1,"hash_algorithm":"sha256","entries":[' + b'[],' * 100_000 + b'[]]}'
        deep = b'{"entries":[{"path":[[]]}]}'
        with mock.patch.object(mr.json, "loads", side_effect=AssertionError("decoded")):
            for data in (shallow, deep):
                with self.subTest(size=len(data)), self.assertRaisesRegex(
                    mr.ManifestError, "JSON structure limits"
                ):
                    mr.parse_manifest(data)

    def test_structure_limit_accepts_escaped_strings_and_maximum_entry_count(self):
        entries = [entry("a[{,}]é"), entry("b")]
        with mock.patch.object(mr, "MAX_FILES", len(entries)):
            self.assertEqual(mr.parse_manifest(manifest(*entries)), entries)

    def test_duplicate_keys_at_both_levels(self):
        valid = manifest(entry())
        for old, new in (
            (b'"version": 1', b'"version": 1, "version": 1'),
            (b'"size": 0', br'"size": 0, "\u0073ize": 0'),
        ):
            with self.subTest(key=old), self.assertRaises(mr.ManifestError):
                mr.parse_manifest(valid.replace(old, new))

    def test_invalid_header_and_entry_count(self):
        for fields in (
            {"version": True}, {"version": 2}, {"hash_algorithm": "SHA256"},
            {"extra": 0}, {"entries": []}, {"entries": {}},
        ):
            with self.subTest(fields=fields), self.assertRaises(mr.ManifestError):
                mr.parse_manifest(manifest(entry(), **fields))
        with self.assertRaises(mr.ManifestError):
            mr.parse_manifest(b'{"version": 1, "entries": []}')

    def test_missing_or_unknown_entry_fields(self):
        incomplete = entry()
        del incomplete["mode"]
        for item in (incomplete, entry(extra=0), []):
            with self.subTest(item=item), self.assertRaises(mr.ManifestError):
                mr.parse_manifest(manifest(item))

    def test_invalid_entry_values(self):
        for key, value in (
            ("size", True), ("size", -1), ("mode", False), ("mode", -1),
            ("mode", 512), ("mode", "644"), ("path", 42),
            ("sha256", "A" * 64), ("sha256", "a" * 63), ("sha256", "a" * 64 + "\n"),
        ):
            with self.subTest(key=key, value=value), self.assertRaises(mr.ManifestError):
                mr.parse_manifest(manifest(entry() | {key: value}))

    def test_non_integer_json_syntax_and_oversized_integer(self):
        for number in (b"0.0", b"0e0", b"NaN", b"Infinity", b"-Infinity", b"9" * 5000):
            with self.subTest(size=len(number)), self.assertRaises(mr.ManifestError):
                mr.parse_manifest(manifest(entry()).replace(b'"size": 0', b'"size": ' + number))

    def test_invalid_entry_paths(self):
        for path in (
            "", "/asset", "../asset", "dir/./asset", "dir//asset", "dir\\asset",
            "asset.", "dir /asset", "asset ", "dir./asset",
            "C:asset", "NUL.txt", "asset\x1b", "\ud800", "\u00e9" * 2049, "d/" * 64 + "a",
        ):
            with self.subTest(path=path), self.assertRaises(mr.ManifestError):
                mr.parse_manifest(manifest(entry(path)))

    def test_component_byte_limit(self):
        valid = entry("dir/" + "\u00e9" * 127 + "x")
        self.assertEqual(mr.parse_manifest(manifest(valid)), [valid])
        for path in ("x" * 256, "\u00e9" * 128 + "/asset"):
            with self.subTest(path=path), self.assertRaisesRegex(
                mr.ManifestError, "Invalid manifest entry path"
            ):
                mr.parse_manifest(manifest(entry(path)))

    def test_duplicate_and_unsorted_paths(self):
        for paths in (("a", "a"), ("\u00e9", "z")):
            with self.subTest(paths=paths), self.assertRaises(mr.ManifestError):
                mr.parse_manifest(manifest(*(entry(path) for path in paths)))

    def test_conflicting_path_components(self):
        for paths in (
            ("A", "a"), ("Dir/a", "dir/b"), ("e\u0301/a", "\u00e9/b"),
            ("asset", "asset/child"),
        ):
            with self.subTest(paths=paths), self.assertRaises(mr.ManifestError):
                mr.parse_manifest(manifest(*(entry(path) for path in paths)))

    def test_document_byte_limit(self):
        data = manifest(entry())
        with mock.patch.object(mr, "MAX_MANIFEST_BYTES", len(data)):
            self.assertEqual(mr.parse_manifest(data), [entry()])
            with self.assertRaises(mr.ManifestError):
                mr.parse_manifest(data + b" ")

    def test_entry_count_limit(self):
        with mock.patch.object(mr, "MAX_FILES", 1), self.assertRaises(mr.ManifestError):
            mr.parse_manifest(manifest(entry("a"), entry("b")))

    def test_descendant_limit_counts_files_and_distinct_directory_prefixes(self):
        entries = [entry("a/b/x"), entry("a/b/y")]
        with mock.patch.object(mr, "MAX_DESCENDANTS", 4):
            self.assertEqual(mr.parse_manifest(manifest(*entries)), entries)
            with self.assertRaisesRegex(mr.ManifestError, "descendant limit"):
                mr.parse_manifest(manifest(*entries, entry("a/c/z")))

    def test_aggregate_size_limit(self):
        entries = [entry("a", size=mr.MAX_INPUT_BYTES), entry("b")]
        self.assertEqual(mr.parse_manifest(manifest(*entries)), entries)
        entries[1]["size"] = 1
        with self.assertRaises(mr.ManifestError):
            mr.parse_manifest(manifest(*entries))

    def test_manifest_must_be_disjoint_and_contained(self):
        # Invalid operands must be rejected before an anchor is needed.
        for path in ("tree/reference.json", "tree", "../reference.json"):
            with self.subTest(path=path), self.assertRaises(mr.InputError):
                mr.load_manifest(None, "tree", path)


@unittest.skipUnless(sys.platform == "linux", "requires Linux descriptor operations")
class ManifestFilesystemTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        (self.root / "tree").mkdir()
        self.anchor = self.enterContext(mr.open_anchor(self.root))
        self.reference = self.root / "reference.json"

    def test_byte_stable_generation_and_round_trip(self):
        tree = self.root / "tree"
        (tree / "\u00e9").write_bytes(b"")
        (tree / "z").write_bytes(b"abc")
        (tree / "z").chmod(0o640)
        expected = mr.scan_tree(self.anchor, "tree")
        first = mr.generate_manifest(self.anchor, "tree")
        self.assertEqual(first, mr.generate_manifest(self.anchor, "tree"))
        self.assertIn("\u00e9".encode("utf-8"), first)
        self.assertEqual(first.count(b"\n"), 1)
        self.assertTrue(first.endswith(b"\n"))
        self.reference.write_bytes(first)
        with mock.patch.object(mr, "READ_CHUNK_BYTES", 7):
            self.assertEqual(mr.load_manifest(self.anchor, "tree", "reference.json"), expected)

    def test_generation_rejects_empty_tree(self):
        with self.assertRaises(mr.InputError):
            mr.generate_manifest(self.anchor, "tree")

    def test_generation_enforces_document_byte_limit(self):
        (self.root / "tree" / "a").touch()
        with mock.patch.object(mr, "MAX_MANIFEST_BYTES", 1), self.assertRaises(mr.ManifestError):
            mr.generate_manifest(self.anchor, "tree")

    def test_manifest_rejects_symlink_and_hard_link(self):
        self.reference.write_bytes(manifest(entry()))
        (self.root / "symlink.json").symlink_to("reference.json")
        os.link(self.reference, self.root / "hardlink.json")
        for path in ("symlink.json", "hardlink.json", "reference.json"):
            with self.subTest(path=path), self.assertRaises(mr.InputError):
                mr.load_manifest(self.anchor, "tree", path)

    def test_oversized_manifest_rejected_before_read(self):
        self.reference.write_bytes(manifest(entry()))
        with mock.patch.object(mr, "MAX_MANIFEST_BYTES", 1), mock.patch.object(mr.os, "read") as read:
            with self.assertRaises(mr.ManifestError):
                mr.load_manifest(self.anchor, "tree", "reference.json")
        read.assert_not_called()

    def test_observed_manifest_truncation_is_input_error(self):
        self.reference.write_bytes(manifest(entry()))
        read = os.read

        def truncate_then_read(fd, size):
            self.reference.write_bytes(b"")
            return read(fd, size)

        with mock.patch.object(mr.os, "read", side_effect=truncate_then_read):
            with self.assertRaisesRegex(mr.InputError, "changed during read"):
                mr.load_manifest(self.anchor, "tree", "reference.json")
