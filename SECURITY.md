# Security

Do not open a public issue. Use GitHub private vulnerability reporting: open the **Security** tab of [repository](https://github.com/QidarSarhan/mirroredrelease) and choose [**Report a vulnerability**](https://github.com/QidarSarhan/mirroredrelease/security/advisories/new). Use a minimal synthetic reproduction and include the environment and affected version.

Use designated secret-free local snapshots. Relative filenames and hashes can expose information. Review output before sharing it.

The [limits](skills/mirroredrelease/references/limits.md) describe the filesystem checks. The Linux unit suite includes link, mount and mutation cases. Re-run it on the target filesystem.

## Known limits

The builder caps `product.json` and each required bundle source file at 1 MiB.

Verification retains paths from both trees. CPython can use roughly 16 KiB for each near-limit path containing a non-BMP character. Manifest generation can allocate the complete JSON before the 16 MiB output check. This allocation estimate uses up to 10,000 paths per tree. To check a 256 MiB worker, run `verify` and `manifest` on synthetic trees of that size under the worker's memory cap.

## Windows coverage

The following 57 tests remain Linux-only. They require Linux filesystem primitives and skip on Windows. Each class entry covers all tests in that class.

- `tests/test_cli.py` — `FilesystemCLITests` (13). Covers filesystem-backed verification, manifests, schemas and demos. The stdout flush failure test also requires `/dev/full`.
- `tests/test_facts.py` — `DocumentationFacts.test_expected_transcript_matches_bundled_cli`, `DocumentationFacts.test_demo_json_fields_match_bundled_report_schema`, and `DocumentationFacts.test_documented_exit_codes_match_the_cli` (3). Covers both demo stages and documented runtime exit codes.
- `tests/test_manifest.py` — `ManifestFilesystemTests` (6). Covers descriptor-backed generation and reads, link rejection, and read limits and truncation.
- `tests/test_scan.py` — `ScanTests` (19). Covers real tree scans, fingerprinting, limits, mutation detection and read failures.
- `tests/test_security.py` — `FilesystemTests` (14). Covers anchored traversal, filesystem object rejection, mount identity, replacement detection and descriptor cleanup.
- `tests/test_build.py` — `BuildTests.test_packaged_demo` and `BuildTests.test_dist_rejects_linked_output_directory` (2). These exercise the packaged Linux CLI and Linux directory symlink behavior.
