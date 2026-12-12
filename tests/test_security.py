"""Filesystem safety checks with synthetic inputs."""
import os
from pathlib import Path
import stat
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest import mock

SCRIPT_DIR = Path(__file__).resolve().parents[1] / "skills" / "mirroredrelease" / "scripts"
sys.path.insert(0, str(SCRIPT_DIR))
import mirroredrelease as mr  # noqa: E402


class RelativePathTests(unittest.TestCase):
    def test_preserves_spelling(self):
        self.assertEqual(mr.relative_parts("Build/cafe\u0301.txt"), ("Build", "cafe\u0301.txt"))

    def test_rejects_nonportable_paths(self):
        for path in (
            "", ".", "../outside", "a/../b", "a/./b", "/tmp/a", "//server/share",
            "a//b", "a/", "C:a", "C:/a", r"\\server\share", r"\\?\C:\a",
            "a:stream", "a\\b", "nested/NUL.txt", "COM1", "a\x00b",
            "a\x1bb", "a\x85b", "a\udcff", "a.", "a /b",
            "a<b", "a>b", 'a"b', "a|b", "a?b", "a*b",
        ):
            with self.subTest(path=repr(path)), self.assertRaises(mr.InputError):
                mr.relative_parts(path)

    def test_path_length_and_depth_limits(self):
        self.assertEqual(len(mr.relative_parts("/".join(["a"] * 64))), 64)
        max_path = ("\u00e9" * 127 + "/") * 16 + "a" * 16
        self.assertEqual(len(mr.relative_parts(max_path)), 17)
        for path in ("/".join(["a"] * 65), max_path + "a"):
            with self.subTest(length=len(path)), self.assertRaisesRegex(mr.InputError, "path limit"):
                mr.relative_parts(path)

    def test_disjoint_operands(self):
        for a, b in (
            ("a", "a"), ("a", "a/sub"), ("a/sub", "a"),
            ("a", "a/manifest.json"), ("a", "A/sub"),
        ):
            with self.subTest(a=a, b=b), self.assertRaises(mr.InputError):
                mr.require_disjoint(a, b)
        mr.require_disjoint("a", "ab")
        mr.require_disjoint("a/one", "a/two")
        mr.require_disjoint("a", "manifest.json")

    def test_rejects_unsupported_platform(self):
        with mock.patch.object(mr.sys, "platform", "win32"):
            with self.assertRaises(mr.InputError), mr.open_anchor("."):
                self.fail("Unexpected anchor")


class FileKindTests(unittest.TestCase):
    def test_device_and_socket_modes_rejected(self):
        for mode in (stat.S_IFCHR, stat.S_IFBLK, stat.S_IFSOCK):
            with self.subTest(mode=mode), self.assertRaises(mr.InputError):
                mr._file_kind(SimpleNamespace(st_mode=mode, st_nlink=1))


@unittest.skipUnless(sys.platform == "linux", "requires Linux descriptor operations")
class FilesystemTests(unittest.TestCase):
    def setUp(self):
        workspace = self.enterContext(tempfile.TemporaryDirectory())
        self.root = Path(workspace) / "root"
        self.root.mkdir()
        self.tree = self.root / "tree"
        self.tree.mkdir()
        self.outside = Path(workspace) / "outside"
        self.outside.mkdir()

    def scan(self):
        with mr.open_anchor(self.root) as anchor, mr.walk_files(anchor, "tree") as files:
            return {path: os.read(fd, 64) for path, fd, _ in files}

    def test_reads_nested_file_and_external_manifest(self):
        (self.tree / "sub").mkdir()
        (self.tree / "sub" / "file.txt").write_bytes(b"fixture")
        (self.root / "manifest.json").write_bytes(b"{}")
        self.assertEqual(self.scan(), {"sub/file.txt": b"fixture"})
        with mr.open_anchor(self.root) as anchor:
            with mr.open_operand(anchor, "manifest.json", "file") as fd:
                self.assertEqual(os.read(fd, 64), b"{}")

    def test_operand_traversal_rejected(self):
        with mr.open_anchor(self.root) as anchor:
            with self.assertRaises(mr.InputError), mr.open_operand(anchor, "../outside", "directory"):
                self.fail("Unexpected operand")

    def test_anchor_link_rejected_at_leaf_and_intermediate_component(self):
        (self.outside / "sub").mkdir()
        link = self.root / "link"
        link.symlink_to(self.outside, target_is_directory=True)
        for selected in (link, link / "sub"):
            with self.subTest(selected=selected), self.assertRaises(mr.InputError):
                with mr.open_anchor(selected):
                    self.fail("Unexpected anchor")

    def test_operand_intermediate_symlink_rejected(self):
        (self.outside / "manifest.json").touch()
        (self.root / "link").symlink_to(self.outside, target_is_directory=True)
        with mr.open_anchor(self.root) as anchor:
            with self.assertRaises(mr.InputError):
                with mr.open_operand(anchor, "link/manifest.json", "file"):
                    self.fail("Unexpected operand")

    def test_descendant_symlink_rejected(self):
        (self.tree / "link").symlink_to(self.outside, target_is_directory=True)
        with self.assertRaises(mr.InputError):
            self.scan()

    def test_hard_links_rejected_as_manifest_and_assets(self):
        original = self.outside / "original"
        original.write_bytes(b"fixture")
        linked = self.tree / "linked.json"
        os.link(original, linked)
        with mr.open_anchor(self.root) as anchor:
            with self.assertRaises(mr.InputError):
                with mr.open_operand(anchor, "tree/linked.json", "file"):
                    self.fail("Unexpected operand")
        with self.assertRaises(mr.InputError):
            self.scan()

    def test_fifo_rejected(self):
        os.mkfifo(self.tree / "pipe")
        with self.assertRaises(mr.InputError):
            self.scan()

    def test_rejects_ambiguous_sibling_names(self):
        for first, second in (("File", "file"), ("caf\u00e9", "cafe\u0301")):
            with self.subTest(first=first):
                left, right = self.tree / first, self.tree / second
                left.touch()
                right.touch()
                try:
                    self.assertEqual(len(list(self.tree.iterdir())), 2)
                    with self.assertRaises(mr.InputError):
                        self.scan()
                finally:
                    left.unlink()
                    right.unlink(missing_ok=True)

    def test_rejects_invalid_utf8_filename(self):
        fd = os.open(os.fsencode(self.tree) + b"/bad-\xff", os.O_CREAT | os.O_WRONLY, 0o600)
        os.close(fd)
        with self.assertRaises(mr.InputError):
            self.scan()

    def test_rejects_device_or_mount_identity_change(self):
        asset = self.tree / "file"
        asset.touch()
        boundary = mr._boundary
        asset_inode = asset.stat().st_ino

        for device_delta, mount_delta in ((1, 0), (0, 1)):
            with self.subTest(device=device_delta, mount=mount_delta):
                def changed_boundary(fd, metadata):
                    device, mount = boundary(fd, metadata)
                    if metadata.st_ino == asset_inode:
                        return device + device_delta, mount + mount_delta
                    return device, mount

                with mock.patch.object(mr, "_boundary", side_effect=changed_boundary):
                    with self.assertRaisesRegex(mr.InputError, "mount boundary"):
                        self.scan()

    def test_anchor_rejects_actual_proc_mount_crossing(self):
        if not Path("/proc").is_mount():
            self.skipTest("proc is not a separate mount")
        with mr.open_anchor("/") as anchor:
            with self.assertRaisesRegex(mr.InputError, "mount boundary"):
                with mr.open_operand(anchor, "proc", "directory"):
                    self.fail("Unexpected operand")

    def test_missing_mount_field_fails_closed(self):
        with mock.patch("builtins.open", mock.mock_open(read_data=b"pos:\t0\n")):
            with self.assertRaisesRegex(mr.InputError, "mount identity"):
                with mr.open_anchor(self.root):
                    self.fail("Unexpected anchor")

    def test_replacement_between_discovery_and_open_is_rejected(self):
        asset = self.tree / "file"
        asset.touch()
        replacement = self.root / "replacement"
        replacement.touch()
        original_open = os.open

        def replace_on_open(name, flags, *, dir_fd=None):
            if name == asset.name:
                replacement.replace(asset)
            return original_open(name, flags, dir_fd=dir_fd)

        with mr.open_anchor(self.root) as anchor:
            with mock.patch.object(mr.os, "open", side_effect=replace_on_open):
                with self.assertRaisesRegex(mr.InputError, "changed during open"):
                    with mr.walk_files(anchor, "tree") as files:
                        list(files)

    def test_early_walk_exit_closes_file_descriptor(self):
        (self.tree / "file").touch()
        with mr.open_anchor(self.root) as anchor:
            with mr.walk_files(anchor, "tree") as files:
                _, fd, _ = next(files)
                os.fstat(fd)
            with self.assertRaises(OSError):
                os.fstat(fd)
