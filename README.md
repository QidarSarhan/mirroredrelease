# MirroredRelease

MirroredRelease compares staged release directories or a staged directory and a supplied manifest by path, size, SHA-256 digest and POSIX permission bits.

The entry point is `python3 -I skills/mirroredrelease/scripts/mirroredrelease.py`. Python 3.11 on Linux is the target. CLI behavior and platform coverage are **UNPROVEN**. [CLI and format contract](skills/mirroredrelease/references/input-format.md) · [Limits](skills/mirroredrelease/references/limits.md)

## Synthetic demo

Run from the product root.

```sh
python3 -I skills/mirroredrelease/scripts/mirroredrelease.py demo --stage match
python3 -I skills/mirroredrelease/scripts/mirroredrelease.py demo --stage drift
```

The match stage should report `IDENTICAL` (exit 0). The drift stage should report `CONTENT_MISMATCH` at `widget.txt` (exit 3). The two drift-stage copies have the same size and different digests. The release owner chooses the reference copy.

In a skill host, invoke "Use $mirroredrelease to run the match and drift demo." Actual CLI capture, host execution and demo timing are **UNPROVEN**. [Expected synthetic transcript](docs/demo/mirroredrelease-output.txt)

Repository: https://github.com/QidarSarhan/mirroredrelease. Apache-2.0 licensed. Name clearance is **UNPROVEN**; this is not a trademark search.
