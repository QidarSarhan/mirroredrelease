# CLI and format contract

This is the v0.1.0 CLI contract. Run both README demo stages on Linux to check the bundled examples.

```text
demo [--stage match|drift] [--output text|json]
verify --root DIR --mirror-a RELDIR (--mirror-b RELDIR | --manifest RELFILE) [--output text|json]
manifest --root DIR RELDIR
schema manifest|verify-output
--help
--version
```

Invoke from the product root with `python3 -I skills/mirroredrelease/scripts/mirroredrelease.py`. Demo defaults to `match` and reads bundled synthetic fixtures. Verify and demo default to text. Manifest and schema emit JSON. Schema reads the bundled schema selected by name and resolves no external references.

Use `--option=value` for a named option whose path begins with a hyphen, for example `--mirror-a=-stage`. For manifest generation, put `--` before a positional path that begins with a hyphen, as in `manifest --root DIR -- -stage`.

## Inputs and comparison

`--root` anchors operands on the local filesystem. Operands and entry paths use slash-delimited relative UTF-8 paths. Reject absolute paths, empty, dot and parent components, Win32-forbidden characters (`\`, `:`, `<`, `>`, `"`, `|`, `?`, `*`), reserved DOS device names, components ending in an ASCII period or space, and Unicode C0/C1 controls. Preserve exact spelling. Within each input reject case-folding or Unicode NFC collisions between sibling components, including directory prefixes in manifest paths. Reject manifest file paths that are also directory prefixes.

Live mirror directories must be distinct and disjoint. A manifest must be outside the scanned tree. Redirect generated manifests outside that tree. See [Limits](limits.md) for filesystem checks and caps.

Include every regular file, including zero-byte files. Ignore empty directories, mtime, ownership, ACLs and extended attributes. Compare by exact relative path, size in bytes, SHA-256 over the raw bytes and POSIX mode masked to octal 0777. Treat archives, sidecars and metadata documents as opaque bytes. Reject a zero-file input.

## Manifest v1

See [manifest.schema.json](manifest.schema.json). A manifest is UTF-8 JSON with exact fields and no duplicate keys. Each entry uses a unique path in strictly increasing UTF-8 byte order. Size and mode use JSON integer syntax and reject booleans. Digest uses exactly 64 lowercase hex digits. Apply the input rules and caps as well as the schema. Compare tree to manifest with the manifest as side B, including paths found on only one side.

## Report v1

See [verify-output.schema.json](verify-output.schema.json). Emit `IDENTICAL`, `MISMATCH` or `ERROR`. Summary contains `files_a`, `files_b`, `bytes_a`, `bytes_b`, `paired_paths` and `counts`. The counts object has one integer per finding type, including zeros. A path present on just one side produces `MISSING_A` or `MISSING_B`. On paired paths, report `SIZE_MISMATCH`, `CONTENT_MISMATCH` and `MODE_MISMATCH` independently. Value findings use `a` and `b` for the corresponding sizes, digests or modes. Sort findings by UTF-8 path bytes, then finding type.

Successful comparisons, including mismatches, use `error: null`. Runtime errors that can still be written use null summary, an empty findings array, and an error object with code `INPUT_ERROR` (exit 6) or `INVALID_MANIFEST` (exit 7). JSON and text use stable UTF-8 encoding and LF. Exclude host paths, clocks and tool build IDs. Escape untrusted filenames in text reports and send bounded diagnostics to stderr.

## Exit codes

- `0` — Identical or successful non-comparison command.
- `1` — Invalid command or arguments.
- `2` — Path missing from either comparison input.
- `3` — Size or digest differs.
- `4` — Reserved.
- `5` — Permission bits differ.
- `6` — Filesystem error, unsupported input, scan limit or observed mutation. A missing operand on disk is a filesystem error.
- `7` — Malformed manifest or manifest parsing limit.
- `8` — Stdout write failure.

Return the lowest applicable mismatch code after a complete comparison. An input or I/O error prevents a parity verdict. Usage and manifest/schema command failures detected before writing leave stdout empty.
