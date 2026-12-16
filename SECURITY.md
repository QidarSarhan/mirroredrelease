# Security

Do not open a public issue. Use GitHub private vulnerability reporting: open the **Security** tab of [repository](https://github.com/QidarSarhan/mirroredrelease) and choose [**Report a vulnerability**](https://github.com/QidarSarhan/mirroredrelease/security/advisories/new). Use a minimal synthetic reproduction and include the environment and affected version.

Use designated secret-free local snapshots. Relative filenames and hashes can expose information. Review output before sharing it.

The [limits](skills/mirroredrelease/references/limits.md) describe the filesystem checks. The Linux unit suite includes link, mount and mutation cases. Re-run it on the target filesystem.

## Known limits

The builder caps `product.json`, each required bundle source, documentation input and previous checksum at 1 MiB each. Use a trusted build tree. Descriptor and path checks detect changes during individual reads, but cannot guarantee a consistent snapshot across files.

The CLI retains at most 16 MiB of UTF-8 file paths per scanned tree plus fingerprint records. Verification streams findings after counting them. Manifest generation checks the 16 MiB document budget incrementally. JSON parsing, directory spelling checks and Python object overhead still require additional memory. Test under the intended worker limit with long Unicode paths and dense manifests.

## Windows coverage

The following 57 tests remain Linux-only. They require Linux filesystem primitives and skip on Windows. Each class entry covers all tests in that class.

- `tests/test_cli.py` — `FilesystemCLITests` (13). Covers filesystem-backed verification, manifests, schemas and demos. The stdout flush failure test also requires `/dev/full`.
- `tests/test_facts.py` — `DocumentationFacts.test_expected_transcript_matches_bundled_cli`, `DocumentationFacts.test_demo_json_fields_match_bundled_report_schema`, and `DocumentationFacts.test_documented_exit_codes_match_the_cli` (3). Covers both demo stages and documented runtime exit codes.
- `tests/test_manifest.py` — `ManifestFilesystemTests` (6). Covers descriptor-backed generation and reads, link rejection, and read limits and truncation.
- `tests/test_scan.py` — `ScanTests` (19). Covers real tree scans, fingerprinting, limits, mutation detection and read failures.
- `tests/test_security.py` — `FilesystemTests` (14). Covers anchored traversal, filesystem object rejection, mount identity, replacement detection and descriptor cleanup.
- `tests/test_build.py` — `BuildTests.test_packaged_demo` and `BuildTests.test_dist_rejects_linked_output_directory` (2). These exercise the packaged Linux CLI and Linux directory symlink behavior.
