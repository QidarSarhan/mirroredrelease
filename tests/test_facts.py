"""Check documented facts and the expected synthetic demo transcript."""
import ast
import json
from pathlib import Path
import re
import runpy
import stat
import sys
import tempfile
import unittest

from test_cli import SCRIPT, SKILL, cli


ROOT = SKILL.parents[1]
REFERENCES = SKILL / "references"
CLI = runpy.run_path(str(SCRIPT), run_name="mirroredrelease_facts")
STAGES = (("match", 0, "IDENTICAL"), ("drift", 3, "MISMATCH"))


class DocumentationFacts(unittest.TestCase):
    def test_product_script_and_dependency_counts(self):
        facts = json.loads((ROOT / "product.json").read_bytes())["facts"]
        scripts = list(SCRIPT.parent.glob("*.py"))
        self.assertEqual(facts["scripts"]["value"], len(scripts))
        imports = set()
        for script in scripts:
            for node in ast.walk(ast.parse(script.read_bytes())):
                if isinstance(node, ast.Import):
                    imports.update(alias.name.split(".")[0] for alias in node.names)
                elif isinstance(node, ast.ImportFrom) and node.module and not node.level:
                    imports.add(node.module.split(".")[0])
        self.assertEqual(facts["dependencies"]["value"], 0)
        self.assertFalse(imports - sys.stdlib_module_names)

    def test_documented_version(self):
        metadata = json.loads((ROOT / "product.json").read_bytes())
        version = metadata["version"]
        self.assertEqual(version, CLI["VERSION"])
        self.assertIn(f"v{version}", (REFERENCES / "input-format.md").read_text(encoding="utf-8"))
        result = cli("--version")
        self.assertEqual((result.returncode, result.stdout, result.stderr),
                         (0, f"mirroredrelease {version}\n".encode(), b""))

    def test_documented_flags_are_in_cli_help(self):
        contract = (REFERENCES / "input-format.md").read_text(encoding="utf-8")
        synopsis = contract.split("```text\n", 1)[1].split("```", 1)[0]
        for line in synopsis.splitlines():
            command = line.split()[0]
            args = ("--help",) if command.startswith("--") else (command, "--help")
            with self.subTest(command=command):
                result = cli(*args)
                self.assertEqual((result.returncode, result.stderr), (0, b""))
                for flag in re.findall(r"--[a-z][a-z-]*", line):
                    self.assertIn(flag.encode(), result.stdout)

    def test_documented_hyphen_operand_syntax(self):
        skill = (SKILL / "SKILL.md").read_text(encoding="utf-8")
        for syntax in ("--root=release", "--mirror-a=stage", "--mirror-b=mirror",
                       "--manifest=manifest.json", "-- stage"):
            self.assertIn(syntax, skill)

    def test_windows_coverage_inventory(self):
        def linux_gated(node):
            return any(
                isinstance(decorator, ast.Call)
                and ast.unparse(decorator.func) == "unittest.skipUnless"
                and "sys.platform" in ast.unparse(decorator.args[0])
                and "linux" in ast.unparse(decorator.args[0])
                for decorator in node.decorator_list
            )

        expected = {}
        for source in sorted((ROOT / "tests").glob("test_*.py")):
            tree = ast.parse(source.read_bytes())
            groups = []
            for node in tree.body:
                if not isinstance(node, ast.ClassDef):
                    continue
                methods = [method for method in node.body
                           if isinstance(method, ast.FunctionDef)
                           and method.name.startswith("test_")]
                if linux_gated(node):
                    groups.append(([node.name], len(methods)))
                else:
                    names = [f"{node.name}.{method.name}" for method in methods
                             if linux_gated(method)]
                    if names:
                        groups.append((names, len(names)))
            if groups:
                expected[source.name], = groups

        total = sum(count for _, count in expected.values())
        for file in ("SECURITY.md",):
            with self.subTest(file=file):
                document = (ROOT / file).read_text(encoding="utf-8")
                self.assertIn(f"The following {total} tests remain Linux-only", document)
                actual = {
                    name: (sorted(re.findall(r"`([^`]+)`", labels)), int(count))
                    for name, labels, count in re.findall(
                        r"(?m)^- `tests/(test_\w+\.py)`\s+.\s+(.+?) \((\d+)\)\.", document
                    )
                }
                self.assertEqual(actual, {name: (sorted(labels), count)
                                          for name, (labels, count) in expected.items()})

    def test_schema_path_patterns_match_portable_spelling(self):
        manifest = json.loads((REFERENCES / "manifest.schema.json").read_bytes())
        report = json.loads((REFERENCES / "verify-output.schema.json").read_bytes())
        manifest_path = manifest["properties"]["entries"]["items"]["properties"]["path"]
        report_paths = [branch["properties"]["path"]
                        for branch in report["$defs"]["finding"]["oneOf"]]
        for path_schema in (manifest_path, *report_paths):
            pattern = re.compile(path_schema["pattern"])
            for path in ("-stage/widget.txt", "a b/.hidden", "COM10/data", "a. b"):
                with self.subTest(path=path, pattern=pattern.pattern):
                    self.assertEqual("/".join(CLI["relative_parts"](path)), path)
                    self.assertIsNotNone(pattern.fullmatch(path))
            for path in ("widget.", "a /b", "a./b", "a/b ", "a<b", "a>b",
                         'a"b', "a|b", "a?b", "a*b", "a:b", r"a\b", "a/\x85b",
                         "a/Nul .txt", "LPT\u00b2/data", "a/../b", "a//b"):
                with self.subTest(path=path, pattern=pattern.pattern):
                    with self.assertRaises(CLI["InputError"]):
                        CLI["relative_parts"](path)
                    self.assertIsNone(pattern.fullmatch(path))

    def test_documented_exit_codes(self):
        contract = (REFERENCES / "input-format.md").read_text(encoding="utf-8")
        documented = dict(re.findall(r"(?m)^- `([0-8])` [^\n]*? ([A-Z][^\n]*)$", contract))
        self.assertEqual(list(documented), list("012345678"))
        for code, phrase in enumerate((
            "Identical", "Invalid command", "Path missing", "Size or digest", "Reserved",
            "Permission bits", "Filesystem error", "Malformed manifest", "Stdout write",
        )):
            self.assertTrue(documented[str(code)].startswith(phrase))
        self.assertEqual(CLI["_FINDING_EXIT_CODES"], {
            "MISSING_A": 2, "MISSING_B": 2, "SIZE_MISMATCH": 3,
            "CONTENT_MISMATCH": 3, "MODE_MISMATCH": 5,
        })

    @unittest.skipUnless(sys.platform == "linux", "requires Linux filesystem primitives")
    def test_documented_exit_codes_match_the_cli(self):
        contract = (REFERENCES / "input-format.md").read_text(encoding="utf-8")
        documented = {
            description: int(code)
            for code, description in re.findall(r"(?m)^- `([0-8])` [^\n]*? ([A-Z][^\n]*)$", contract)
        }

        def expect(prefix, result):
            expected, = (code for description, code in documented.items()
                         if description.startswith(prefix))
            self.assertEqual(result.returncode, expected, result.stderr)

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            for name in ("a", "b"):
                (root / name).mkdir()
                (root / name / "widget").write_bytes(b"a")
                (root / name / "widget").chmod(0o644)
            verify = ("verify", "--root", str(root), "--mirror-a", "a")
            mirrors = (*verify, "--mirror-b", "b")
            expect("Identical", cli(*mirrors))
            expect("Invalid command", cli())
            (root / "b/widget").chmod(0o600)
            expect("Permission bits", cli(*mirrors))
            (root / "b/widget").write_bytes(b"b")
            expect("Size or digest", cli(*mirrors))
            (root / "b/extra").touch()
            expect("Path missing", cli(*mirrors))
            expect("Filesystem error", cli(*verify, "--mirror-b", "missing"))
            (root / "snapshot.json").write_bytes(b"{")
            expect("Malformed manifest", cli(*verify, "--manifest", "snapshot.json"))
            if Path("/dev/full").exists():
                with open("/dev/full", "wb") as sink:
                    expect("Stdout write", cli(*mirrors, stdout=sink))

    def test_documented_limits(self):
        limits = (REFERENCES / "limits.md").read_text(encoding="utf-8")
        for name, unit, suffix in (
            ("MAX_PATH_BYTES", 1, "UTF-8 bytes per relative path"),
            ("MAX_PATH_COMPONENTS", 1, "components per path"),
            ("MAX_FILES", 1, "regular files"),
            ("MAX_DESCENDANTS", 1, "discovered descendants"),
            ("MAX_INPUT_BYTES", 1024**3, "GiB of input file bytes"),
            ("MAX_MANIFEST_BYTES", 1024**2, "MiB"),
        ):
            with self.subTest(limit=name):
                value, remainder = divmod(CLI[name], unit)
                self.assertEqual(remainder, 0)
                self.assertIn(f"{value:,} {suffix}", limits)

    def test_fixture_bytes_and_permissions(self):
        modes = set()
        for stage, expected in (("a", b"widget-v1\n"), ("match", b"widget-v1\n"),
                                ("drift", b"widget-v2\n")):
            with self.subTest(stage=stage):
                directory = SKILL / "assets" / "demo" / stage
                self.assertEqual(sorted(path.name for path in directory.iterdir()), ["widget.txt"])
                fixture = directory / "widget.txt"
                info = fixture.lstat()
                self.assertTrue(stat.S_ISREG(info.st_mode))
                self.assertEqual(fixture.read_bytes(), expected)
                modes.add(stat.S_IMODE(info.st_mode))
        self.assertEqual(len(modes), 1)

    @unittest.skipUnless(sys.platform == "linux", "requires Linux filesystem primitives")
    def test_expected_transcript_matches_bundled_cli(self):
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        self.assertIn("docs/demo/mirroredrelease-output.txt", readme)
        sections = [b"Expected output for the synthetic match and drift stages. Run the README demo commands to compare.\n"]
        for stage, code, status in STAGES:
            with self.subTest(stage=stage):
                self.assertIn(f"demo --stage {stage}", readme)
                result = cli("demo", "--stage", stage)
                self.assertEqual((result.returncode, result.stderr), (code, b""))
                self.assertTrue(result.stdout.startswith(status.encode() + b"\n"))
                sections.append(f"demo --stage {stage} (expected exit {code})\n".encode()
                                + result.stdout)
        saved = (ROOT / "docs/demo/mirroredrelease-output.txt").read_bytes()
        self.assertEqual(saved, b"\n".join(sections))

    @unittest.skipUnless(sys.platform == "linux", "requires Linux filesystem primitives")
    def test_demo_json_fields_match_bundled_report_schema(self):
        schema = json.loads((REFERENCES / "verify-output.schema.json").read_bytes())
        for stage, code, status in STAGES:
            with self.subTest(stage=stage):
                result = cli("demo", "--stage", stage, "--output", "json")
                self.assertEqual((result.returncode, result.stderr), (code, b""))
                report = json.loads(result.stdout)
                branch = next(option for option in schema["oneOf"]
                              if option["properties"]["status"]["const"] == status)
                self.assertEqual(set(report), set(branch["required"]))
                self.assertEqual((report["schema_version"], report["status"], report["error"]),
                                 (1, status, None))
                summary = schema["$defs"]["summary"]
                self.assertEqual(set(report["summary"]), set(summary["required"]))
                self.assertEqual(set(report["summary"]["counts"]),
                                 set(summary["properties"]["counts"]["required"]))
                for key, value in report["summary"].items():
                    fields = summary["properties"][key]
                    if key == "counts":
                        values = [(count, fields["properties"][name])
                                  for name, count in value.items()]
                    else:
                        values = [(value, fields)]
                    for number, rules in values:
                        self.assertEqual(rules["type"], "integer")
                        self.assertIs(type(number), int)
                        self.assertGreaterEqual(number, rules["minimum"])
                self.assertIsInstance(report["mismatches"], list)
                expected_findings = [] if stage == "match" else [("CONTENT_MISMATCH", "widget.txt")]
                self.assertEqual([(item["type"], item["path"]) for item in report["mismatches"]],
                                 expected_findings)
                for item in report["mismatches"]:
                    finding = next(option for option in schema["$defs"]["finding"]["oneOf"]
                                   if option["properties"]["type"]["const"] == item["type"])
                    self.assertEqual(set(item), set(finding["required"]))
                    for key in ("path", "a", "b"):
                        value = item[key]
                        rules = finding["properties"][key]
                        self.assertIsInstance(value, str)
                        self.assertGreaterEqual(len(value), rules["minLength"])
                        self.assertLessEqual(len(value), rules["maxLength"])
                        self.assertIsNotNone(re.fullmatch(rules["pattern"], value))
