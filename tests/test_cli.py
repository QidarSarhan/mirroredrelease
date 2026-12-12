"""CLI contract tests using synthetic release snapshots."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


SKILL = Path(__file__).resolve().parents[1] / "skills" / "mirroredrelease"
SCRIPT = SKILL / "scripts" / "mirroredrelease.py"


def cli(*args, script=SCRIPT, **options):
    options.setdefault("stdout", subprocess.PIPE)
    return subprocess.run(
        [sys.executable, "-I", str(script), *args],
        stderr=subprocess.PIPE, check=False, timeout=10, **options,
    )


class ArgumentTests(unittest.TestCase):
    def test_help(self):
        for args in (("--help",), ("verify", "--help")):
            with self.subTest(args=args):
                result = cli(*args)
                self.assertEqual(result.returncode, 0)
                self.assertTrue(result.stdout.startswith(b"usage: mirroredrelease"))
                self.assertEqual(result.stderr, b"")

    def test_version(self):
        result = cli("--version")
        self.assertEqual((result.returncode, result.stdout, result.stderr),
                         (0, b"mirroredrelease 0.1.0\n", b""))

    def test_invalid_arguments_emit_only_bounded_diagnostic(self):
        for args in (
            (), ("unknown\x1b[31m",), ("demo", "--out", "json"),
            ("demo", "--stage", "../outside"), ("demo", "--output", "xml"),
            ("schema", "../../outside"), ("manifest", "a"),
        ):
            with self.subTest(args=args):
                result = cli(*args)
                self.assertEqual((result.returncode, result.stdout), (1, b""))
                self.assertEqual(result.stderr, b"Invalid command or arguments. Use --help.\n")

    def test_verify_requires_exactly_one_destination(self):
        base = ("verify", "--root", ".", "--mirror-a", "a")
        for args in (base, base + ("--mirror-b", "b", "--manifest", "manifest.json")):
            with self.subTest(args=args):
                result = cli(*args)
                self.assertEqual((result.returncode, result.stdout), (1, b""))
                self.assertTrue(result.stderr)

    def test_help_and_diagnostics_use_lf_bytes(self):
        help_result = cli("--help")
        self.assertEqual(help_result.returncode, 0)
        self.assertGreater(help_result.stdout.count(b"\n"), 1)
        self.assertTrue(help_result.stdout.endswith(b"\n"))
        self.assertNotIn(b"\r", help_result.stdout)
        error_result = cli()
        self.assertEqual(error_result.returncode, 1)
        self.assertTrue(error_result.stderr.endswith(b"\n"))
        self.assertNotIn(b"\r", error_result.stderr)

    def test_runtime_error_json_excludes_host_paths(self):
        with tempfile.TemporaryDirectory() as workspace:
            root = str(Path(workspace) / "unused")
            result = cli("verify", "--root", root, "--mirror-a", "a",
                         "--mirror-b", "../outside", "--output", "json")
        self.assertEqual(result.returncode, 6)
        self.assertEqual(result.stderr, b"INPUT_ERROR: Invalid relative path component.\n")
        self.assertNotIn(b"outside", result.stderr + result.stdout)
        self.assertNotIn(root.encode("utf-8"), result.stderr + result.stdout)
        self.assertEqual(json.loads(result.stdout), {
            "schema_version": 1, "status": "ERROR", "summary": None,
            "mismatches": [], "error": {"code": "INPUT_ERROR"},
        })


@unittest.skipUnless(sys.platform == "linux", "requires Linux filesystem primitives")
class FilesystemCLITests(unittest.TestCase):
    def setUp(self):
        workspace = tempfile.TemporaryDirectory()
        self.addCleanup(workspace.cleanup)
        self.root = Path(workspace.name).resolve()
        for side in ("a", "b"):
            directory = self.root / side
            directory.mkdir()
            file = directory / "widget.txt"
            file.write_bytes(b"widget-v1\n")
            file.chmod(0o644)

    def verify(self, *args):
        return cli("verify", "--root", str(self.root), "--mirror-a", "a", *args)

    def test_identical_default_text(self):
        result = self.verify("--mirror-b", "b")
        self.assertEqual((result.returncode, result.stderr), (0, b""))
        self.assertTrue(result.stdout.startswith(b"IDENTICAL\n"))
        self.assertIn(b"Paired paths: 1\n", result.stdout)

    def test_stable_json_and_content_drift(self):
        (self.root / "b/widget.txt").write_bytes(b"widget-v2\n")
        args = ("--mirror-b", "b", "--output", "json")
        result = self.verify(*args)
        self.assertEqual((result.returncode, result.stderr), (3, b""))
        self.assertEqual(result.stdout, self.verify(*args).stdout)
        self.assertTrue(result.stdout.endswith(b"\n"))
        document = json.loads(result.stdout)
        self.assertEqual((document["schema_version"], document["status"], document["error"]),
                         (1, "MISMATCH", None))
        finding, = document["mismatches"]
        self.assertEqual((finding["type"], finding["path"]), ("CONTENT_MISMATCH", "widget.txt"))
        self.assertNotEqual(finding["a"], finding["b"])

    def test_missing_path_takes_precedence_over_other_findings(self):
        (self.root / "b/extra").touch()
        (self.root / "b/widget.txt").write_bytes(b"changed")
        (self.root / "b/widget.txt").chmod(0o600)
        result = self.verify("--mirror-b", "b", "--output", "json")
        self.assertEqual((result.returncode, result.stderr), (2, b""))
        self.assertEqual([item["type"] for item in json.loads(result.stdout)["mismatches"]],
                         ["MISSING_A", "CONTENT_MISMATCH", "MODE_MISMATCH", "SIZE_MISMATCH"])

    def test_mode_only_exit_and_text_details(self):
        (self.root / "b/widget.txt").chmod(0o600)
        result = self.verify("--mirror-b", "b")
        self.assertEqual((result.returncode, result.stderr), (5, b""))
        self.assertIn(b'MODE_MISMATCH "widget.txt" A=420 B=384\n', result.stdout)

    def test_text_escapes_unicode_format_characters(self):
        (self.root / "a/widget\u202e.txt").touch()
        result = self.verify("--mirror-b", "b")
        self.assertEqual((result.returncode, result.stderr), (2, b""))
        self.assertIn(br'MISSING_B "widget\u202e.txt"' + b"\n", result.stdout)
        self.assertNotIn("\u202e".encode("utf-8"), result.stdout)

    def test_sidecars_are_read_as_opaque_bytes(self):
        for name in ("widget.sha256", "version.json"):
            (self.root / "a" / name).write_bytes(b'{"widget": 1}')
            (self.root / "b" / name).write_bytes(b'{ "widget":1}')
        result = self.verify("--mirror-b", "b", "--output", "json")
        self.assertEqual((result.returncode, result.stderr), (3, b""))
        self.assertEqual(
            [(item["path"], item["type"]) for item in json.loads(result.stdout)["mismatches"]],
            [("version.json", "CONTENT_MISMATCH"), ("widget.sha256", "CONTENT_MISMATCH")],
        )

    def test_manifest_export_rejects_windows_aliases(self):
        for name in ("widget.txt.", "widget.txt ", "release?.txt"):
            with self.subTest(name=name):
                file = self.root / "a" / name
                file.touch()
                result = cli("manifest", "--root", str(self.root), "a")
                file.unlink()
                self.assertEqual((result.returncode, result.stdout), (6, b""))
                self.assertIn(b"Invalid relative path component", result.stderr)

    def test_manifest_generation_and_verification_with_read_only_inputs(self):
        (self.root / "a").rename(self.root / "-stage")
        (self.root / "b").rename(self.root / "-mirror")
        file = self.root / "-stage/widget.txt"
        file.chmod(0o444)
        root_option = f"--root={self.root}"
        verify = ("verify", root_option, "--mirror-a=-stage")
        self.assertEqual(cli(*verify, "--mirror-b=-mirror").returncode, 5)
        result = cli("manifest", root_option, "--", "-stage")
        self.assertEqual((result.returncode, result.stderr), (0, b""))
        self.assertEqual(json.loads(result.stdout)["entries"][0]["mode"], 0o444)
        (self.root / "-snapshot.json").write_bytes(result.stdout)
        verified = cli(*verify, "--manifest=-snapshot.json", "--output", "json")
        self.assertEqual((verified.returncode, verified.stderr), (0, b""))
        self.assertEqual(json.loads(verified.stdout)["status"], "IDENTICAL")
        self.assertEqual(file.stat().st_mode & 0o777, 0o444)
        self.assertEqual(file.read_bytes(), b"widget-v1\n")

    def test_bad_manifest_reports_exit_seven(self):
        (self.root / "snapshot.json").write_bytes(b"{")
        result = self.verify("--manifest", "snapshot.json")
        self.assertEqual((result.returncode, result.stdout), (7, b"ERROR INVALID_MANIFEST\n"))
        self.assertTrue(result.stderr.startswith(b"INVALID_MANIFEST:"))

    def test_failed_manifest_command_leaves_stdout_empty(self):
        result = cli("manifest", "--root", str(self.root), "missing")
        self.assertEqual((result.returncode, result.stdout), (6, b""))
        self.assertTrue(result.stderr.startswith(b"INPUT_ERROR:"))

    def test_schemas_match_bundled_documents(self):
        for name in ("manifest", "verify-output"):
            with self.subTest(name=name):
                result = cli("schema", name, cwd=self.root)
                expected = (SKILL / "references" / f"{name}.schema.json").read_bytes()
                self.assertEqual((result.returncode, result.stderr), (0, b""))
                self.assertEqual(json.loads(result.stdout), json.loads(expected))
                self.assertTrue(result.stdout.endswith(b"\n"))

    def test_demo_selects_only_the_requested_bundled_stage(self):
        script = self.root / "skill/scripts/mirroredrelease.py"
        script.parent.mkdir(parents=True)
        script.write_bytes(SCRIPT.read_bytes())
        demo = script.parents[1] / "assets/demo"
        for name in ("a", "match"):
            folder = demo / name
            folder.mkdir(parents=True)
            file = folder / "widget.txt"
            file.write_bytes(b"one")
            file.chmod(0o644)
        match = cli("demo", script=script)
        self.assertEqual((match.returncode, match.stderr), (0, b""))
        self.assertTrue(match.stdout.startswith(b"IDENTICAL\n"))
        (demo / "match").rename(demo / "drift")
        (demo / "drift/widget.txt").write_bytes(b"two")
        drift = cli("demo", "--stage", "drift", script=script)
        self.assertEqual((drift.returncode, drift.stderr), (3, b""))
        self.assertIn(b'CONTENT_MISMATCH "widget.txt"', drift.stdout)

    @unittest.skipUnless(Path("/dev/full").exists(), "requires /dev/full")
    def test_stdout_flush_failure_returns_eight(self):
        with open("/dev/full", "wb") as sink:
            for args in (("--help",), ("verify", "--root", str(self.root),
                                       "--mirror-a", "a", "--mirror-b", "b")):
                with self.subTest(args=args):
                    result = cli(*args, stdout=sink)
                    self.assertEqual(result.returncode, 8)
                    self.assertEqual(result.stderr, b"Cannot write stdout.\n")


if __name__ == "__main__":
    unittest.main()
