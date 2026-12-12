"""Scan fingerprints from synthetic files on Linux."""
import hashlib
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock


SCRIPT_DIR = Path(__file__).resolve().parents[1] / "skills" / "mirroredrelease" / "scripts"
sys.path.insert(0, str(SCRIPT_DIR))
import mirroredrelease as mr  # noqa: E402


@unittest.skipUnless(sys.platform == "linux", "requires Linux descriptor operations")
class ScanTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.tree = self.root / "tree"
        self.tree.mkdir()

    def asset(self, path, data):
        target = self.tree / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
        return target

    def scan(self):
        with mr.open_anchor(self.root) as anchor:
            return mr.scan_tree(anchor, "tree")

    def test_known_fingerprint(self):
        self.asset("file", b"abc").chmod(0o640)
        self.assertEqual(self.scan(), [{
            "path": "file",
            "size": 3,
            "mode": 0o640,
            "sha256": "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad",
        }])

    def test_includes_zero_byte_file(self):
        self.asset("empty", b"")
        entry, = self.scan()
        self.assertEqual(entry["size"], 0)
        self.assertEqual(entry["sha256"], hashlib.sha256(b"").hexdigest())

    def test_empty_tree_is_rejected(self):
        with self.assertRaisesRegex(mr.InputError, "no regular files"):
            self.scan()

    def test_empty_directories_are_ignored(self):
        (self.tree / "empty").mkdir()
        self.asset("dir/file", b"x")
        self.assertEqual([item["path"] for item in self.scan()], ["dir/file"])

    def test_orders_full_paths_by_utf8_bytes_and_preserves_spelling(self):
        for path in ("z", "a/file", "\u00e9", "a.txt", "cafe\u0301", "Zebra"):
            self.asset(path, b"x")
        expected = ["Zebra", "a.txt", "a/file", "cafe\u0301", "z", "\u00e9"]
        first = self.scan()
        self.assertEqual([item["path"] for item in first], expected)
        self.assertEqual(self.scan(), first)

    def test_streams_in_bounded_chunks(self):
        data = b"\x00abc\xffdef"
        self.asset("file", data)
        with mock.patch.object(mr, "READ_CHUNK_BYTES", 3):
            with mock.patch.object(mr.os, "read", wraps=os.read) as read:
                entry, = self.scan()
        self.assertEqual([call.args[1] for call in read.call_args_list], [3, 3, 2, 1])
        self.assertEqual(entry["sha256"], hashlib.sha256(data).hexdigest())

    def test_mode_masks_special_bits(self):
        asset = self.asset("file", b"x")
        asset.chmod(0o4751)
        self.assertEqual(self.scan()[0]["mode"], 0o751)
        asset.chmod(0o640)
        self.assertEqual(self.scan()[0]["mode"], 0o640)

    def test_mtime_between_scans_does_not_change_fingerprint(self):
        asset = self.asset("file", b"x")
        before = self.scan()
        original = asset.stat()
        os.utime(asset, ns=(original.st_atime_ns, original.st_mtime_ns - 2_000_000_000))
        self.assertEqual(self.scan(), before)

    def test_file_cap_allows_exact_limit_and_counts_zero_byte_files(self):
        self.asset("first", b"")
        with mock.patch.object(mr, "MAX_FILES", 1):
            self.assertEqual(len(self.scan()), 1)
            self.asset("second", b"")
            with self.assertRaisesRegex(mr.InputError, "file limit"):
                self.scan()

    def test_descendant_cap_counts_nested_empty_directories(self):
        self.asset("dir/file", b"x")
        with mock.patch.object(mr, "MAX_DESCENDANTS", 2):
            self.assertEqual(len(self.scan()), 1)
            (self.tree / "dir" / "empty").mkdir()
            with self.assertRaisesRegex(mr.InputError, "descendant limit"):
                self.scan()

    def test_byte_cap_is_cumulative(self):
        self.asset("one", b"ab")
        self.asset("two", b"cd")
        with mock.patch.object(mr, "MAX_INPUT_BYTES", 4):
            self.assertEqual(sum(item["size"] for item in self.scan()), 4)
        with mock.patch.object(mr, "MAX_INPUT_BYTES", 3):
            with self.assertRaisesRegex(mr.InputError, "byte limit"):
                self.scan()

    def test_oversized_file_is_rejected_before_read(self):
        self.asset("file", b"abc")
        with mock.patch.object(mr, "MAX_INPUT_BYTES", 2):
            with mock.patch.object(mr.os, "read") as read:
                with self.assertRaisesRegex(mr.InputError, "byte limit"):
                    self.scan()
        read.assert_not_called()

    def test_truncation_during_read_is_rejected(self):
        asset = self.asset("file", b"abc")
        self.assert_mutation_rejected(lambda: asset.write_bytes(b""))

    def test_growth_during_read_is_rejected(self):
        asset = self.asset("file", b"abc")
        self.assert_mutation_rejected(lambda: asset.write_bytes(b"abcd"))

    def test_same_size_rewrite_during_read_is_rejected(self):
        asset = self.asset("file", b"abc")
        original = asset.stat()

        def rewrite():
            asset.write_bytes(b"xyz")
            os.utime(asset, ns=(original.st_atime_ns, original.st_mtime_ns - 2_000_000_000))

        self.assert_mutation_rejected(rewrite)

    def test_mode_change_during_read_is_rejected(self):
        asset = self.asset("file", b"abc")
        asset.chmod(0o640)
        self.assert_mutation_rejected(lambda: asset.chmod(0o600))

    def test_new_hard_link_during_read_is_rejected(self):
        asset = self.asset("file", b"abc")
        self.assert_mutation_rejected(lambda: os.link(asset, self.root / "link"))

    def test_directory_change_during_scan_is_rejected(self):
        self.asset("file", b"abc")
        self.tree.chmod(0o700)
        self.assert_mutation_rejected(
            lambda: self.tree.chmod(0o750), "directory changed during scan"
        )

    def test_read_error_has_bounded_diagnostic(self):
        self.asset("file", b"abc")
        with mock.patch.object(mr.os, "read", side_effect=OSError("synthetic detail")):
            with self.assertRaisesRegex(mr.InputError, r"^Cannot read input file\.$"):
                self.scan()

    def assert_mutation_rejected(self, mutate, message="file changed during read"):
        read = os.read

        def change_once(fd, length):
            fake_read.side_effect = read
            mutate()
            return read(fd, length)

        with mock.patch.object(mr.os, "read", side_effect=change_once) as fake_read:
            with self.assertRaisesRegex(mr.InputError, message):
                self.scan()
