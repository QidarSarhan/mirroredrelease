"""Build drift and skill archive tests."""

import hashlib
import json
import os
from pathlib import Path
import runpy
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
import zipfile


ROOT = Path(__file__).resolve().parents[1]
SLUG = "mirroredrelease"
SKILL = Path("skills", SLUG)
ARCHIVE = f"{SLUG}-skill.zip"
ENTRIES = [
    f"{SLUG}/{name}"
    for name in (
        "SKILL.md",
        "agents/openai.yaml",
        "assets/demo/a/widget.txt",
        "assets/demo/drift/widget.txt",
        "assets/demo/match/widget.txt",
        "references/input-format.md",
        "references/limits.md",
        "references/manifest.schema.json",
        "references/verify-output.schema.json",
        "scripts/mirroredrelease.py",
    )
]


class BuildTests(unittest.TestCase):
    def setUp(self):
        workspace = tempfile.TemporaryDirectory()
        self.addCleanup(workspace.cleanup)
        self.root = Path(workspace.name)
        (self.root / "tools").mkdir()
        shutil.copyfile(ROOT / "tools/build.py", self.root / "tools/build.py")
        shutil.copyfile(ROOT / "product.json", self.root / "product.json")
        (self.root / "docs").mkdir()
        for name in ("README.md", "README.ar.md", "docs/quickstart.md.in", "docs/README.ar.md.in"):
            shutil.copyfile(ROOT / name, self.root / name)
        for name in ENTRIES:
            source = Path("skills", name)
            destination = self.root / source
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(ROOT / source, destination)
        self.agent = self.root / SKILL / "agents/openai.yaml"
        self.dist = self.root / "dist"

    def run_python(self, script, *args, cwd=None):
        return subprocess.run(
            [sys.executable, "-I", str(script), *args],
            cwd=self.root if cwd is None else cwd,
            capture_output=True,
            text=True,
            timeout=15,
        )

    def run_build(self, *args):
        return self.run_python(self.root / "tools/build.py", *args)

    def make_dist(self):
        result = self.run_build("--dist")
        self.assertEqual(result.returncode, 0, result.stderr)
        return self.dist / ARCHIVE

    def test_check_is_read_only(self):
        metadata = self.agent.read_bytes()
        result = self.run_build("--check")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.agent.read_bytes(), metadata)
        self.assertFalse(self.dist.exists())

    def test_stale_metadata_blocks_check_and_dist_until_regeneration(self):
        stale = self.agent.read_bytes().replace(b"invocation: false", b"invocation: true")
        self.agent.write_bytes(stale)
        for flag in ("--check", "--dist"):
            result = self.run_build(flag)
            self.assertEqual(result.returncode, 1, result.stderr)
            self.assertIn("openai.yaml is stale", result.stderr)
            self.assertEqual(self.agent.read_bytes(), stale)
        self.assertFalse(self.dist.exists())
        result = self.run_build()
        self.assertEqual(result.returncode, 0, result.stderr)
        result = self.run_build("--check")
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_build_file_size_limit(self):
        limit = 1024**2
        fixture = Path("assets/demo/a/widget.txt")
        (self.root / SKILL / fixture).write_bytes(b"x" * limit)
        self.assertEqual(self.run_build("--check").returncode, 0)
        for relative, flags in (
            (SKILL / fixture, ("--check", "--dist")),
            (Path("product.json"), ("--check",)),
        ):
            with self.subTest(path=relative):
                with (self.root / relative).open("ab") as source:
                    source.truncate(limit + 1)
                for flag in flags:
                    result = self.run_build(flag)
                    self.assertEqual((result.returncode, result.stdout), (1, ""))
                    self.assertEqual(
                        result.stderr,
                        f"build: {relative.as_posix()} exceeds the 1 MiB build file limit\n",
                    )
                self.assertFalse(self.dist.exists())

    def test_duplicate_invocation_policy_blocks_check(self):
        product = self.root / "product.json"
        product.write_bytes(product.read_bytes().replace(
            b"{", b'{"allow_implicit_invocation": true,', 1
        ))
        result = self.run_build("--check")
        self.assertEqual((result.returncode, result.stdout), (1, ""))
        self.assertEqual(result.stderr, "build: product.json contains a duplicate key\n")

    def test_oversized_previous_checksum_is_rejected_before_copy(self):
        self.dist.mkdir()
        archive = self.dist / ARCHIVE
        checksum = self.dist / "SHA256SUMS"
        archive.write_bytes(b"previous archive")
        checksum.write_bytes(b"x" * 17)
        module = runpy.run_path(str(self.root / "tools/build.py"))
        build_dist = module["build_dist"]
        with patch.dict(build_dist.__globals__, MAX_BUILD_FILE_BYTES=16):
            with patch.object(shutil, "copy2") as copy:
                with self.assertRaisesRegex(module["BuildError"], "dist/SHA256SUMS exceeds"):
                    build_dist({})
                copy.assert_not_called()
        self.assertEqual(archive.read_bytes(), b"previous archive")
        self.assertEqual(checksum.read_bytes(), b"x" * 17)
        self.assertEqual(sorted(path.name for path in self.dist.iterdir()), ["SHA256SUMS", ARCHIVE])

    def test_deep_product_json_returns_build_error(self):
        depth = 10_000
        (self.root / "product.json").write_bytes(b"[" * depth + b"]" * depth)
        result = self.run_build("--check")
        self.assertEqual(result.returncode, 1, result.stderr)
        # Python versions differ on whether deep nesting raises RecursionError; both are clean one-line diagnostics.
        self.assertIn(result.stderr, ("build: product.json exceeds the JSON nesting limit\n",
                                      "build: product.json must identify mirroredrelease\n"))
        self.assertEqual(result.stdout, "")

    def test_checksum_growth_after_open_aborts_publication(self):
        self.dist.mkdir()
        checksum = self.dist / "SHA256SUMS"
        checksum.write_bytes(b"old")
        module = runpy.run_path(str(self.root / "tools/build.py"))
        publish = module["_publish"]
        original = os.fstat
        calls = []

        def grow_after_stat(fd):
            info = original(fd)
            if not calls:
                calls.append(fd)
                with checksum.open("ab") as stream:
                    stream.write(b"x" * 16)
            return info

        with patch.dict(publish.__globals__, MAX_BUILD_FILE_BYTES=16):
            with patch.object(os, "fstat", grow_after_stat):
                with self.assertRaisesRegex(module["BuildError"], "SHA256SUMS exceeds"):
                    publish(b"new", b"new")
        self.assertEqual(checksum.read_bytes(), b"old" + b"x" * 16)
        self.assertFalse((self.dist / ARCHIVE).exists())

    def test_unrelated_dist_file_is_preserved(self):
        self.dist.mkdir()
        other = self.dist / "keep"
        other.write_bytes(b"original")
        result = self.run_build("--dist")
        self.assertEqual(result.returncode, 1)
        self.assertIn("unrelated", result.stderr)
        self.assertEqual(other.read_bytes(), b"original")

    def test_regenerate_bilingual_quick_start_and_check_drift(self):
        english = self.root / "README.md"
        arabic = self.root / "README.ar.md"
        original = english.read_bytes()
        english.write_bytes(original.replace(b"## Quick Start\n", b"## Quick Start\nstale\n"))
        arabic.unlink()
        self.assertEqual(self.run_build("--check").returncode, 1)
        result = self.run_build()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(english.read_bytes(), original)
        self.assertEqual(arabic.read_bytes(), (self.root / "docs/README.ar.md.in").read_bytes())
        self.assertEqual(self.run_build("--check").returncode, 0)
        for guide in (english, arabic, self.root / SKILL / "SKILL.md"):
            content = guide.read_text(encoding="utf-8")
            for token in ("Linux", "Python 3.11", "demo --stage match", "demo --stage drift",
                          "`status`", "`IDENTICAL`", "`MISMATCH`", "`mismatches[0].type`",
                          "`CONTENT_MISMATCH`", "`widget.txt`"):
                self.assertIn(token, content)
        for stage in ("match", "drift"):
            command = f"python3 -I skills/mirroredrelease/scripts/mirroredrelease.py demo --stage {stage}"
            self.assertIn(command, arabic.read_text(encoding="utf-8"))
        self.assertIn("رمز الخروج 3", arabic.read_text(encoding="utf-8"))

    def test_failed_distribution_replacement_preserves_existing_pair(self):
        archive = self.make_dist()
        checksum = self.dist / "SHA256SUMS"
        original = (archive.read_bytes(), checksum.read_bytes())
        script = self.root / SKILL / "scripts/mirroredrelease.py"
        with script.open("ab") as stream:
            stream.write(b"\n# Changed input\n")

        build = runpy.run_path(str(self.root / "tools/build.py"))["main"]

        def deny_exchange(staging, output):
            self.assertEqual(output, self.dist)
            self.assertEqual((archive.read_bytes(), checksum.read_bytes()), original)
            digest = hashlib.sha256((staging / ARCHIVE).read_bytes()).hexdigest()
            self.assertEqual((staging / "SHA256SUMS").read_bytes(),
                             f"{digest}  {ARCHIVE}\n".encode("ascii"))
            raise PermissionError("injected exchange failure")

        with patch.dict(build.__globals__, _exchange=deny_exchange):
            self.assertEqual(build(["--dist"]), 1)
        self.assertEqual((archive.read_bytes(), checksum.read_bytes()), original)
        self.assertEqual(list(self.root.glob(".build-*")), [])

    def test_changed_distribution_publishes_complete_generation(self):
        archive = self.make_dist()
        checksum = self.dist / "SHA256SUMS"
        old = archive.read_bytes(), checksum.read_bytes()
        with (self.root / SKILL / "SKILL.md").open("ab") as source:
            source.write(b"\nNew release\n")
        result = self.run_build("--dist")
        if sys.platform == "linux":
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertNotEqual(archive.read_bytes(), old[0])
            digest = hashlib.sha256(archive.read_bytes()).hexdigest()
            self.assertEqual(checksum.read_bytes(), f"{digest}  {ARCHIVE}\n".encode("ascii"))
        else:
            self.assertEqual(result.returncode, 1)
            self.assertEqual((archive.read_bytes(), checksum.read_bytes()), old)
        self.assertEqual(list(self.root.glob(".build-*")), [])

    def test_missing_required_file(self):
        (self.root / SKILL / "references/manifest.schema.json").unlink()
        result = self.run_build("--dist")
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn("manifest.schema.json", result.stderr)
        self.assertFalse(self.dist.exists())

    def test_archive_exact_layout_and_metadata(self):
        with zipfile.ZipFile(self.make_dist()) as bundle:
            self.assertEqual(bundle.namelist(), ENTRIES)
            for entry in bundle.infolist():
                self.assertEqual(entry.date_time, (1980, 1, 1, 0, 0, 0))
                self.assertEqual(entry.create_system, 3)
                mode = 0o100755 if "/scripts/" in entry.filename else 0o100644
                self.assertEqual(entry.external_attr >> 16, mode)

    def test_archive_bytes_are_stable_after_source_timestamp_change(self):
        archive = self.make_dist()
        original = archive.read_bytes()
        os.utime(self.agent, (100, 100))
        self.assertEqual(self.make_dist().read_bytes(), original)

    def test_checksum_matches_archive(self):
        archive = self.make_dist()
        digest = hashlib.sha256(archive.read_bytes()).hexdigest()
        self.assertEqual(sorted(path.name for path in self.dist.iterdir()), ["SHA256SUMS", ARCHIVE])
        self.assertEqual(
            (self.dist / "SHA256SUMS").read_bytes(), f"{digest}  {ARCHIVE}\n".encode("ascii")
        )

    def test_archive_preserves_schema_and_fixture_bytes(self):
        with zipfile.ZipFile(self.make_dist()) as bundle:
            for name in ENTRIES:
                if name.endswith((".schema.json", "/widget.txt")):
                    with self.subTest(name=name):
                        self.assertEqual(bundle.read(name), (ROOT / "skills" / name).read_bytes())

    def test_archive_excludes_cache_and_unrelated_files(self):
        cache = self.root / SKILL / "scripts/__pycache__"
        cache.mkdir()
        (cache / "unused.pyc").write_bytes(b"synthetic")
        (self.root / SKILL / "extra.txt").write_bytes(b"synthetic")
        (self.root / "unrelated.txt").write_bytes(b"synthetic")
        with zipfile.ZipFile(self.make_dist()) as bundle:
            self.assertEqual(bundle.namelist(), ENTRIES)

    @unittest.skipUnless(sys.platform == "linux", "Linux CLI target")
    def test_packaged_demo(self):
        extracted = self.root / "extracted"
        with zipfile.ZipFile(self.make_dist()) as bundle:
            self.assertEqual(bundle.namelist(), ENTRIES)
            bundle.extractall(extracted, members=ENTRIES)
        skill = extracted / SLUG
        script = Path("scripts/mirroredrelease.py")
        transcript = ["Expected output for the synthetic match and drift stages. Run the README demo commands to compare.\n"]
        for stage, status, code in (("match", "IDENTICAL", 0), ("drift", "MISMATCH", 3)):
            with self.subTest(stage=stage):
                args = ("demo", "--stage", stage)
                result = self.run_python(script, *args, "--output", "json", cwd=skill)
                self.assertEqual(result.returncode, code, result.stderr)
                self.assertEqual(result.stderr, "")
                report = json.loads(result.stdout)
                self.assertEqual(report["status"], status)
                expected = [("widget.txt", "CONTENT_MISMATCH")] if stage == "drift" else []
                self.assertEqual(
                    [(item["path"], item["type"]) for item in report["mismatches"]],
                    expected,
                )
                result = self.run_python(script, *args, cwd=skill)
                self.assertEqual(result.returncode, code, result.stderr)
                self.assertEqual(result.stderr, "")
                transcript.append(f"demo --stage {stage} (expected exit {code})\n" + result.stdout)
        saved = (ROOT / "docs/demo/mirroredrelease-output.txt").read_text(encoding="utf-8")
        self.assertEqual("\n".join(transcript), saved)

    @unittest.skipUnless(sys.platform.startswith("linux"), "Linux link semantics")
    def test_dist_rejects_linked_output_directory(self):
        target = self.root / "redirect"
        target.mkdir()
        self.dist.symlink_to(target, target_is_directory=True)
        result = self.run_build("--dist")
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertEqual(list(target.iterdir()), [])


if __name__ == "__main__":
    unittest.main()
