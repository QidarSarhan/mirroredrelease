"""Compare staged release snapshots by path, size, SHA-256 and mode."""
import argparse
from contextlib import closing, contextmanager
import hashlib
from itertools import count
import json
import os
from pathlib import Path
import re
import stat
import sys
import unicodedata


MAX_PATH_BYTES = 4096
MAX_COMPONENT_BYTES = 255
MAX_PATH_COMPONENTS = 64
MAX_FILES = 10_000
MAX_DESCENDANTS = 50_000
MAX_INPUT_BYTES = 64 * 1024**3
READ_CHUNK_BYTES = 1024**2
MAX_MANIFEST_BYTES = 16 * 1024**2
MAX_TREE_PATH_BYTES = 16 * 1024**2
VERSION = "0.1.0"
_SKILL_DIR = Path(os.path.abspath(__file__)).parents[1]
_SCHEMAS = {
    "manifest": "references/manifest.schema.json",
    "verify-output": "references/verify-output.schema.json",
}
_DIGEST = re.compile(r"[0-9a-f]{64}")
_JSON_STRUCTURE = re.compile(rb'\\.|["{}\[\],:]')
_DEVICES = {"CON", "PRN", "AUX", "NUL", "CONIN$", "CONOUT$"}
_DEVICES.update(
    prefix + digit
    for prefix in ("COM", "LPT")
    for digit in "123456789\u00b9\u00b2\u00b3"
)


class InputError(ValueError):
    """A bounded diagnostic that contains no input data."""


class ManifestError(ValueError):
    """An invalid manifest document or a manifest parsing limit violation."""


def relative_parts(path):
    """Validate a portable relative path and preserve its spelling."""
    try:
        encoded = path.encode("utf-8")
    except UnicodeEncodeError:
        raise InputError("Path is not valid UTF-8.") from None
    parts = tuple(path.split("/"))
    if len(encoded) > MAX_PATH_BYTES or len(parts) > MAX_PATH_COMPONENTS:
        raise InputError("Relative path exceeds the path limit.")
    if any(len(component) > MAX_COMPONENT_BYTES for component in encoded.split(b"/")):
        raise InputError("Relative path exceeds the component byte limit.")
    for part in parts:
        if (
            part in ("", ".", "..")
            or any(char in part for char in '\\:<>"|?*')
            or part.endswith((".", " "))
            or any(ord(char) < 32 or 127 <= ord(char) <= 159 for char in part)
            or part.split(".", 1)[0].rstrip(" ").upper() in _DEVICES
        ):
            raise InputError("Invalid relative path component.")
    return parts


def _spelling_key(name):
    normalized = unicodedata.normalize("NFC", name)
    return unicodedata.normalize("NFC", normalized.casefold())


def require_disjoint(mirror_a, other):
    """Reject equal or nested directory and manifest operands."""
    a = tuple(map(_spelling_key, relative_parts(mirror_a)))
    b = tuple(map(_spelling_key, relative_parts(other)))
    shared = min(len(a), len(b))
    if a[:shared] == b[:shared]:
        raise InputError("Input operands must be disjoint.")


def _require_primitives():
    flags = ("O_DIRECTORY", "O_NOFOLLOW", "O_NONBLOCK", "O_CLOEXEC")
    if (
        sys.platform != "linux"
        or not all(getattr(os, flag, 0) for flag in flags)
        or not {os.open, os.stat} <= os.supports_dir_fd
        or os.stat not in os.supports_follow_symlinks
        or os.scandir not in os.supports_fd
    ):
        raise InputError("Required filesystem primitives are unavailable.")


def _mount_id(fd):
    # Linux reports the mount holding the opened descriptor, including bind mounts.
    try:
        with open(f"/proc/self/fdinfo/{fd}", "rb") as info:
            for line in info:
                key, _, value = line.partition(b":")
                if key == b"mnt_id":
                    value = value.strip()
                    if 0 < len(value) <= 20 and value.isdigit() and int(value) > 0:
                        return int(value)
                    break
    except OSError:
        pass
    raise InputError("Filesystem mount identity is unavailable.")


def _boundary(fd, metadata):
    return metadata.st_dev, _mount_id(fd)


def _file_kind(metadata):
    if stat.S_ISDIR(metadata.st_mode):
        return "directory"
    if stat.S_ISREG(metadata.st_mode) and metadata.st_nlink == 1:
        return "file"
    raise InputError("Unsupported filesystem object.")


def _snapshot_fields(metadata):
    # Reading can update atime. Only compare metadata relevant to mutation.
    return (
        metadata.st_dev, metadata.st_ino, metadata.st_size, metadata.st_mode,
        metadata.st_nlink, metadata.st_mtime_ns, metadata.st_ctime_ns,
    )


def _open_checked(parent, name, expected, boundary=None, discovered=None):
    """Open one component and transfer descriptor ownership to the caller."""
    fd = None
    try:
        if discovered is None:
            discovered = os.stat(name, dir_fd=parent, follow_symlinks=False)
        kind = _file_kind(discovered)
        if expected is not None and kind != expected:
            raise InputError("Unexpected filesystem object type.")
        flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC
        if kind == "directory":
            flags |= os.O_DIRECTORY
        fd = os.open(name, flags, dir_fd=parent)
        opened = os.fstat(fd)
        if (
            _file_kind(opened) != kind
            or (opened.st_dev, opened.st_ino) != (discovered.st_dev, discovered.st_ino)
            or (kind == "file" and _snapshot_fields(opened) != _snapshot_fields(discovered))
        ):
            raise InputError("Filesystem object changed during open.")
        if boundary is not None and _boundary(fd, opened) != boundary:
            raise InputError("Filesystem mount boundary crossed.")
        result = fd, opened
        fd = None
        return result
    except OSError:
        raise InputError("Cannot open input filesystem object.") from None
    finally:
        if fd is not None:
            os.close(fd)


@contextmanager
def open_anchor(root):
    """Open the selected Linux directory without following symlink components."""
    _require_primitives()
    root = os.fsdecode(root)
    if not root or "\x00" in root:
        raise InputError("Invalid workspace root.")
    start = "/" if root.startswith("/") else "."
    fd, metadata = _open_checked(None, start, "directory")
    try:
        for part in root.split("/"):
            if part and part != ".":
                next_fd, metadata = _open_checked(fd, part, "directory")
                os.close(fd)
                fd = next_fd
        yield fd, _boundary(fd, metadata)
    finally:
        os.close(fd)


@contextmanager
def _open_operand(anchor, path, kind):
    parts = relative_parts(path)
    parent, boundary = anchor
    fd = None
    try:
        for index, part in enumerate(parts):
            expected = kind if index == len(parts) - 1 else "directory"
            next_fd, opened = _open_checked(parent, part, expected, boundary)
            if fd is not None:
                os.close(fd)
            fd = parent = next_fd
        yield fd, opened
    finally:
        if fd is not None:
            os.close(fd)


@contextmanager
def open_operand(anchor, path, kind):
    """Open a directory or single-link regular file beneath the anchor."""
    with _open_operand(anchor, path, kind) as (fd, _):
        yield fd


def _walk(directory, boundary, prefix, descendants):
    spellings = set()
    try:
        before = os.fstat(directory)
        with os.scandir(directory) as entries:
            for entry in entries:
                if next(descendants) > MAX_DESCENDANTS:
                    raise InputError("Input tree exceeds the descendant limit.")
                path = f"{prefix}/{entry.name}" if prefix else entry.name
                relative_parts(path)
                spelling = _spelling_key(entry.name)
                if spelling in spellings:
                    raise InputError("Ambiguous sibling path spellings.")
                spellings.add(spelling)
                discovered = entry.stat(follow_symlinks=False)
                fd, opened = _open_checked(
                    directory, entry.name, None, boundary, discovered
                )
                try:
                    if stat.S_ISDIR(opened.st_mode):
                        yield from _walk(fd, boundary, path, descendants)
                    else:
                        yield path, fd, opened
                finally:
                    os.close(fd)
        if _snapshot_fields(os.fstat(directory)) != _snapshot_fields(before):
            raise InputError("Input directory changed during scan.")
    except OSError:
        raise InputError("Cannot traverse input directory.") from None


@contextmanager
def walk_files(anchor, path):
    """Yield (relative path, fd, stat) tuples whose fds last until advance."""
    with open_operand(anchor, path, "directory") as directory:
        with closing(_walk(directory, anchor[1], "", count(1))) as entries:
            yield entries


def _fingerprint(fd, opened):
    digest = hashlib.sha256()
    remaining = opened.st_size
    try:
        while remaining:
            chunk = os.read(fd, min(remaining, READ_CHUNK_BYTES))
            if not chunk:
                raise InputError("Input file changed during read.")
            digest.update(chunk)
            remaining -= len(chunk)
        if os.read(fd, 1) or _snapshot_fields(os.fstat(fd)) != _snapshot_fields(opened):
            raise InputError("Input file changed during read.")
    except OSError:
        raise InputError("Cannot read input file.") from None
    return digest.hexdigest()


def scan_tree(anchor, path, *, compact=False):
    """Return manifest-shaped fingerprints ordered by relative UTF-8 path bytes."""
    entries = []
    total_bytes = 0
    path_bytes = 0
    with walk_files(anchor, path) as files:
        for relative_path, fd, opened in files:
            if len(entries) == MAX_FILES:
                raise InputError("Input tree exceeds the file limit.")
            key = relative_path.encode("utf-8")
            path_bytes += len(key)
            if path_bytes > MAX_TREE_PATH_BYTES:
                raise InputError("Input tree exceeds the aggregate path byte limit.")
            total_bytes += opened.st_size
            if total_bytes > MAX_INPUT_BYTES:
                raise InputError("Input tree exceeds the byte limit.")
            entries.append({
                "path": key if compact else relative_path,
                "size": opened.st_size,
                "mode": opened.st_mode & 0o777,
                "sha256": _fingerprint(fd, opened),
            })
    if not entries:
        raise InputError("Input tree contains no regular files.")
    entries.sort(key=lambda entry: entry["path"])
    return entries


def _unique_object(pairs):
    fields = {}
    for key, value in pairs:
        if key in fields:
            raise ManifestError("Manifest contains a duplicate key.")
        fields[key] = value
    return fields


def _manifest_integer(token):
    if len(token) > len(str(MAX_INPUT_BYTES)) + 1:
        raise ManifestError("Manifest integer exceeds the allowed range.")
    return int(token)


def _reject_number(_token):
    raise ManifestError("Manifest numbers must use integer syntax.")


def _record_manifest_path(tree, parts, descendants):
    for index, part in enumerate(parts):
        key = _spelling_key(part)
        is_file = index == len(parts) - 1
        if key not in tree:
            if next(descendants) > MAX_DESCENDANTS:
                raise ManifestError("Manifest exceeds the descendant limit.")
            tree[key] = (part, None if is_file else {})
        spelling, children = tree[key]
        if spelling != part or is_file != (children is None):
            raise ManifestError("Manifest contains conflicting path components.")
        tree = children


def _check_manifest_structure(data):
    # Valid JSON manifests have at most three container levels and
    # 10 structural marks per entry plus eight for the enclosing document.
    depth = punctuation = 0
    in_string = False
    for match in _JSON_STRUCTURE.finditer(data):
        token = match[0]
        if token == b'"':
            in_string = not in_string
        elif not in_string:
            if token.startswith(b"\\"):
                raise ManifestError("Invalid manifest JSON escape.")
            punctuation += 1
            if token in (b"{", b"["):
                depth += 1
            elif token in (b"}", b"]"):
                depth -= 1
            if not 0 <= depth <= 3 or punctuation > 10 * MAX_FILES + 8:
                raise ManifestError("Manifest exceeds JSON structure limits.")


def parse_manifest(data):
    """Return validated fingerprint entries from a UTF-8 manifest document."""
    if len(data) > MAX_MANIFEST_BYTES:
        raise ManifestError("Manifest exceeds the document byte limit.")
    _check_manifest_structure(data)
    try:
        document = json.loads(
            data.decode("utf-8"), object_pairs_hook=_unique_object,
            parse_int=_manifest_integer, parse_float=_reject_number,
            parse_constant=_reject_number,
        )
    except (UnicodeDecodeError, json.JSONDecodeError, RecursionError):
        raise ManifestError(
            "Manifest must be valid UTF-8 JSON within parser limits."
        ) from None

    if (
        type(document) is not dict
        or document.keys() != {"version", "hash_algorithm", "entries"}
        or type(document["version"]) is not int
        or document["version"] != 1
        or document["hash_algorithm"] != "sha256"
    ):
        raise ManifestError("Invalid manifest header.")
    entries = document["entries"]
    if type(entries) is not list or not 1 <= len(entries) <= MAX_FILES:
        raise ManifestError("Invalid manifest entry count.")

    tree = {}
    descendants = count(1)
    previous_path = b""
    total_bytes = 0
    for entry in entries:
        if type(entry) is not dict or entry.keys() != {"path", "size", "mode", "sha256"}:
            raise ManifestError("Invalid manifest entry fields.")
        path, size, mode, digest = (
            entry["path"], entry["size"], entry["mode"], entry["sha256"],
        )
        if (
            type(path) is not str
            or type(size) is not int or size < 0
            or type(mode) is not int or not 0 <= mode <= 0o777
            or type(digest) is not str or not _DIGEST.fullmatch(digest)
        ):
            raise ManifestError("Invalid manifest entry value.")
        try:
            parts = relative_parts(path)
        except InputError:
            raise ManifestError("Invalid manifest entry path.") from None
        encoded = path.encode("utf-8")
        if encoded <= previous_path:
            raise ManifestError("Manifest paths must be unique and in UTF-8 byte order.")
        previous_path = encoded
        _record_manifest_path(tree, parts, descendants)
        total_bytes += size
        if total_bytes > MAX_INPUT_BYTES:
            raise ManifestError("Manifest entries exceed the aggregate byte limit.")
    return entries


def load_manifest(anchor, mirror_a, path):
    """Read and validate a manifest outside the selected tree."""
    require_disjoint(mirror_a, path)
    with _open_operand(anchor, path, "file") as (fd, opened):
        if opened.st_size > MAX_MANIFEST_BYTES:
            raise ManifestError("Manifest exceeds the document byte limit.")
        data = bytearray()
        try:
            while len(data) < opened.st_size:
                chunk = os.read(fd, min(opened.st_size - len(data), READ_CHUNK_BYTES))
                if not chunk:
                    raise InputError("Manifest changed during read.")
                data.extend(chunk)
            if os.read(fd, 1) or _snapshot_fields(os.fstat(fd)) != _snapshot_fields(opened):
                raise InputError("Manifest changed during read.")
        except OSError:
            raise InputError("Cannot read manifest.") from None
    return parse_manifest(data)


def generate_manifest(anchor, path):
    """Return deterministic UTF-8 JSON bytes for the scanned tree."""
    entries = scan_tree(anchor, path, compact=True)
    data = bytearray()

    def append(chunk):
        if len(data) + len(chunk) > MAX_MANIFEST_BYTES:
            raise ManifestError("Manifest exceeds the document byte limit.")
        data.extend(chunk)

    append(b'{"version":1,"hash_algorithm":"sha256","entries":[')
    for index, entry in enumerate(entries):
        if index:
            append(b",")
        item = dict(entry, path=entry["path"].decode("utf-8"))
        append(json.dumps(item, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))
    append(b"]}\n")
    return bytes(data)


_FINDING_EXIT_CODES = {
    "MISSING_A": 2,
    "MISSING_B": 2,
    "SIZE_MISMATCH": 3,
    "CONTENT_MISMATCH": 3,
    "MODE_MISMATCH": 5,
}
_PAIRED_FIELDS = (
    ("CONTENT_MISMATCH", "sha256"),
    ("MODE_MISMATCH", "mode"),
    ("SIZE_MISMATCH", "size"),
)


def _findings(entries_a, entries_b):
    """Merge sorted fingerprints without building a union or retaining findings."""
    a, b = iter(entries_a), iter(entries_b)
    left, right = next(a, None), next(b, None)
    while left is not None or right is not None:
        if left is None or (right is not None and right["path"] < left["path"]):
            yield {"path": right["path"], "type": "MISSING_A"}
            right = next(b, None)
        elif right is None or left["path"] < right["path"]:
            yield {"path": left["path"], "type": "MISSING_B"}
            left = next(a, None)
        else:
            for finding_type, field in _PAIRED_FIELDS:
                value_a, value_b = left[field], right[field]
                if value_a != value_b:
                    yield {"path": left["path"], "type": finding_type,
                           "a": value_a, "b": value_b}
            left, right = next(a, None), next(b, None)


def _decoded_findings(entries_a, entries_b):
    for finding in _findings(entries_a, entries_b):
        finding["path"] = finding["path"].decode("utf-8")
        yield finding


def compare_entries(entries_a, entries_b, *, compact=False):
    """The CLI supplies sorted UTF-8 keys and consumes a second merge lazily."""
    if not compact:
        entries_a = sorted(entries_a, key=lambda entry: entry["path"])
        entries_b = sorted(entries_b, key=lambda entry: entry["path"])

    counts = dict.fromkeys(_FINDING_EXIT_CODES, 0)
    for finding in _findings(entries_a, entries_b):
        counts[finding["type"]] += 1
    exit_code = min(
        (_FINDING_EXIT_CODES[kind] for kind, total in counts.items() if total),
        default=0,
    )
    report = {
        "schema_version": 1,
        "status": "MISMATCH" if exit_code else "IDENTICAL",
        "summary": {
            "files_a": len(entries_a),
            "files_b": len(entries_b),
            "bytes_a": sum(entry["size"] for entry in entries_a),
            "bytes_b": sum(entry["size"] for entry in entries_b),
            "paired_paths": len(entries_a) - counts["MISSING_B"],
            "counts": counts,
        },
        "mismatches": (_decoded_findings(entries_a, entries_b) if compact
                       else list(_findings(entries_a, entries_b))),
        "error": None,
    }
    return report, exit_code


class UsageError(ValueError):
    """Invalid command or arguments."""


class StdoutError(OSError):
    """A failed or incomplete stdout write."""


def _write_stdout(data):
    _write_stdout_chunks((data,))


def _write_stdout_chunks(chunks):
    try:
        stream = sys.stdout.buffer
        for chunk in chunks:
            if stream.write(chunk) != len(chunk):
                raise StdoutError()
        stream.flush()
    except (OSError, ValueError):
        raise StdoutError() from None


class ArgumentParser(argparse.ArgumentParser):
    def error(self, message):
        # argparse messages can include untrusted argument text.
        raise UsageError("Invalid command or arguments. Use --help.")

    def _print_message(self, message, file=None):
        if message:
            _write_stdout(message.encode("utf-8"))


def _parser():
    parser = ArgumentParser(prog="mirroredrelease", description=__doc__, allow_abbrev=False)
    parser.add_argument("--version", action="version", version=f"%(prog)s {VERSION}")
    commands = parser.add_subparsers(dest="command", required=True)

    verify = commands.add_parser("verify", allow_abbrev=False)
    verify.add_argument("--root", required=True, metavar="DIR")
    verify.add_argument("--mirror-a", required=True, metavar="RELDIR")
    other = verify.add_mutually_exclusive_group(required=True)
    other.add_argument("--mirror-b", metavar="RELDIR")
    other.add_argument("--manifest", metavar="RELFILE")
    verify.add_argument("--output", choices=("text", "json"), default="text")

    demo = commands.add_parser("demo", allow_abbrev=False)
    demo.add_argument("--stage", choices=("match", "drift"), default="match")
    demo.add_argument("--output", choices=("text", "json"), default="text")

    manifest = commands.add_parser("manifest", allow_abbrev=False)
    manifest.add_argument("--root", required=True, metavar="DIR")
    manifest.add_argument("directory", metavar="RELDIR")

    schema = commands.add_parser("schema", allow_abbrev=False)
    schema.add_argument("name", choices=tuple(_SCHEMAS))
    return parser


def _verify(root, mirror_a, other, *, manifest=False):
    require_disjoint(mirror_a, other)
    with open_anchor(root) as anchor:
        entries_a = scan_tree(anchor, mirror_a, compact=True)
        if manifest:
            entries_b = load_manifest(anchor, mirror_a, other)
            for entry in entries_b:
                entry["path"] = entry["path"].encode("utf-8")
        else:
            entries_b = scan_tree(anchor, other, compact=True)
    return compare_entries(entries_a, entries_b, compact=True)


def _read_schema(name):
    with open_anchor(_SKILL_DIR) as anchor:
        with open_operand(anchor, _SCHEMAS[name], "file") as fd:
            with open(fd, "rb", closefd=False) as stream:
                data = stream.read(MAX_MANIFEST_BYTES + 1)
    if len(data) > MAX_MANIFEST_BYTES:
        raise InputError("Bundled schema exceeds the document byte limit.")
    try:
        return json.loads(data.decode("utf-8"))
    except (ValueError, RecursionError):
        raise InputError("Bundled schema is invalid.") from None


def _json_bytes(document):
    return (json.dumps(document, ensure_ascii=True, separators=(",", ":")) + "\n").encode("utf-8")


def _render_report(report, output):
    if output == "json":
        header = {**report, "mismatches": []}
        prefix, suffix = _json_bytes(header).split(b'"mismatches":[]', 1)
        yield prefix + b'"mismatches":['
        for index, finding in enumerate(report["mismatches"]):
            if index:
                yield b","
            yield _json_bytes(finding)[:-1]
        yield b"]" + suffix
        return
    if report["error"] is not None:
        yield ("ERROR " + report["error"]["code"] + "\n").encode("utf-8")
        return
    summary = report["summary"]
    lines = [
        report["status"],
        f'A: {summary["files_a"]} files, {summary["bytes_a"]} bytes',
        f'B: {summary["files_b"]} files, {summary["bytes_b"]} bytes',
        f'Paired paths: {summary["paired_paths"]}',
    ]
    lines.extend(f"{kind}: {total}" for kind, total in summary["counts"].items())
    yield ("\n".join(lines) + "\n").encode("utf-8")
    for finding in report["mismatches"]:
        path = json.dumps(finding["path"], ensure_ascii=True)
        line = f'{finding["type"]} {path}'
        if "a" in finding:
            line += f' A={finding["a"]} B={finding["b"]}'
        yield (line + "\n").encode("utf-8")


def _command_output(args):
    if args.command == "schema":
        return (_json_bytes(_read_schema(args.name)),), 0
    if args.command == "manifest":
        with open_anchor(args.root) as anchor:
            return (generate_manifest(anchor, args.directory),), 0
    if args.command == "demo":
        report, code = _verify(_SKILL_DIR, "assets/demo/a", f"assets/demo/{args.stage}")
    elif args.manifest is not None:
        report, code = _verify(args.root, args.mirror_a, args.manifest, manifest=True)
    else:
        report, code = _verify(args.root, args.mirror_a, args.mirror_b)
    return _render_report(report, args.output), code


def _run(argv):
    try:
        args = _parser().parse_args(argv)
    except UsageError as error:
        print(error, file=sys.stderr)
        return 1
    except SystemExit as exit_status:
        return exit_status.code

    try:
        data, code = _command_output(args)
    except (InputError, ManifestError, OSError) as error:
        code = 7 if isinstance(error, ManifestError) else 6
        error_code = "INVALID_MANIFEST" if code == 7 else "INPUT_ERROR"
        diagnostic = "Cannot access input filesystem." if isinstance(error, OSError) else str(error)
        print(f"{error_code}: {diagnostic}", file=sys.stderr)
        if args.command not in ("verify", "demo"):
            return code
        data = _render_report({
            "schema_version": 1,
            "status": "ERROR",
            "summary": None,
            "mismatches": [],
            "error": {"code": error_code},
        }, args.output)
    _write_stdout_chunks(data)
    return code


def main(argv=None):
    try:
        return _run(argv)
    except StdoutError:
        print("Cannot write stdout.", file=sys.stderr, flush=True)
        return 8


if __name__ == "__main__":
    sys.stderr.reconfigure(newline='\n')
    exit_code = main()
    if exit_code == 8:
        # A failed buffered stdout flush would be retried by interpreter shutdown.
        os._exit(exit_code)
    raise SystemExit(exit_code)
