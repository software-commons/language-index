"""Fast, read-only schema preflight for SCES source and claim records.

This checks only local JSON structure and record paths. It never qualifies
evidence, changes the index, or substitutes for the pinned SCES validator.
"""

import argparse
from dataclasses import asdict, dataclass
from hashlib import sha256
import json
import os
from pathlib import Path, PurePosixPath
import re
import subprocess
import sys

from jsonschema import Draft202012Validator, FormatChecker


POLICY_COMMIT = "ab26f278422772f2d9e5d4dd016407d14372a710"
SCHEMA_PATH = "evidence/v1/contracts.schema.json"
RECORD_PREFIXES = ("sces/records/source", "sces/records/claim")
MAX_RECORD_BYTES = 4 * 1024 * 1024  # Operational bound, not an SCES validity rule.


class PreflightError(ValueError):
    """The preflight could not safely run on the requested inputs."""


@dataclass(frozen=True, order=True)
class Issue:
    path: str
    field: str
    code: str
    message: str


def git(root, *args):
    env = dict(os.environ, GIT_OPTIONAL_LOCKS="0")
    result = subprocess.run(["git", "-C", str(root), *args],
                            capture_output=True, env=env)
    if result.returncode:
        detail = result.stderr.decode("utf-8", errors="replace").strip()
        raise PreflightError(f"git {' '.join(args)}: {detail or result.returncode}")
    return result.stdout


def unique_pairs(pairs):
    result = {}
    for name, value in pairs:
        if name in result:
            raise ValueError(f"duplicate JSON key: {name}")
        result[name] = value
    return result


def invalid_number(value):
    raise ValueError(f"non-integer JSON number: {value}")


def decode(data):
    return json.loads(data.decode("utf-8"), object_pairs_hook=unique_pairs,
                      parse_float=invalid_number, parse_constant=invalid_number)


def checked_file(root, relative):
    parts = PurePosixPath(relative).parts
    if not parts or any(part in {".", ".."} for part in parts):
        raise PreflightError(f"unsafe path: {relative}")
    path = root.joinpath(*parts)
    if path.resolve() != path or not path.is_file():
        raise PreflightError(f"missing or linked file: {relative}")
    return path


def pinned_policy_file(policy_root, relative):
    data = checked_file(policy_root, relative).read_bytes()
    committed = git(policy_root, "show", f"{POLICY_COMMIT}:{relative}")
    if data != committed:
        raise PreflightError(f"SCES policy file differs from pinned commit: {relative}")
    return data


def load_policy(root, policy_root):
    policy_root = Path(policy_root).resolve()
    head = git(policy_root, "rev-parse", "--verify", "HEAD").decode("ascii").strip()
    if head != POLICY_COMMIT:
        raise PreflightError(f"wrong SCES policy commit: {head}")
    adoption = decode(checked_file(root, "sces/adoption.json").read_bytes())
    manifest = decode(pinned_policy_file(policy_root, "evidence/v1/policy.json"))
    if (not isinstance(adoption, dict) or not isinstance(manifest, dict) or
            manifest.get("policy") != "SCES-1.0" or
            not isinstance(manifest.get("files"), dict)):
        raise PreflightError("invalid SCES adoption or policy manifest")
    files = manifest["files"]
    canonical = (json.dumps(files, ensure_ascii=False, sort_keys=True,
                            separators=(",", ":"), allow_nan=False) + "\n").encode("utf-8")
    bundle = sha256(canonical).hexdigest()
    if manifest.get("sha256") != bundle or adoption.get("policy_sha256") != bundle:
        raise PreflightError("SCES policy bundle does not match adoption pin")
    schema_data = pinned_policy_file(policy_root, SCHEMA_PATH)
    if sha256(schema_data).hexdigest() != files.get(SCHEMA_PATH):
        raise PreflightError("pinned SCES schema bytes do not match policy manifest")
    schema = decode(schema_data)
    Draft202012Validator.check_schema(schema)
    return {
        kind: Draft202012Validator({"$defs": schema["$defs"],
                                    "$ref": f"#/$defs/{kind}"},
                                   format_checker=FormatChecker())
        for kind in ("source", "claim")
    }


def record_kind(relative):
    parts = PurePosixPath(relative).parts
    if len(parts) >= 4 and parts[:2] == ("sces", "records") and parts[2] in {"source", "claim"}:
        return parts[2]
    return None


def all_paths(root):
    paths = []
    for prefix in RECORD_PREFIXES:
        directory = root.joinpath(*PurePosixPath(prefix).parts)
        if not directory.is_dir() or directory.resolve() != directory:
            raise PreflightError(f"missing or linked directory: {prefix}")
        def traversal_error(error):
            raise PreflightError(f"cannot traverse {prefix}: {error}") from error

        for current, dirs, files in os.walk(directory, followlinks=False,
                                            onerror=traversal_error):
            for name in dirs[:]:
                child = Path(current) / name
                if child.resolve() != child:
                    paths.append(child.relative_to(root).as_posix())
                    dirs.remove(name)
            paths.extend((Path(current) / name).relative_to(root).as_posix()
                         for name in files)
    return sorted(paths)


def changed_paths(root, base):
    commit = git(root, "rev-parse", "--verify", "--end-of-options",
                 f"{base}^{{commit}}").decode("ascii").strip()
    changed = git(root, "diff", "--no-ext-diff", "--name-only", "-z", commit,
                  "--", *RECORD_PREFIXES)
    untracked = git(root, "ls-files", "--others", "--exclude-standard", "-z",
                    "--", *RECORD_PREFIXES)
    names = {part.decode("utf-8") for data in (changed, untracked)
             for part in data.split(b"\0") if part}
    return sorted(name for name in names
                  if (root.joinpath(*PurePosixPath(name).parts).exists() or
                      root.joinpath(*PurePosixPath(name).parts).is_symlink()))


def field_name(path):
    result = ""
    for component in path:
        if isinstance(component, int):
            result += f"[{component}]"
        else:
            result += ("." if result else "") + str(component)
    return result or "$"


def scan_record(root, relative, validators):
    kind = record_kind(relative)
    if kind is None:
        return []
    issues = []
    try:
        path = checked_file(root, relative)
    except PreflightError as error:
        return [Issue(relative, "$", "unsafe-path", str(error))]
    if path.suffix != ".json":
        return [Issue(relative, "$", "record-path", "record filename must end in .json")]
    if path.stat().st_size > MAX_RECORD_BYTES:
        return [Issue(relative, "$", "preflight-size-limit",
                      f"record exceeds {MAX_RECORD_BYTES} byte preflight limit")]
    try:
        row = decode(path.read_bytes())
    except (UnicodeError, ValueError, RecursionError) as error:
        return [Issue(relative, "$", "invalid-json", str(error))]
    for error in validators[kind].iter_errors(row):
        field = field_name(error.absolute_path)
        if error.validator == "required":
            missing = re.fullmatch(r"'([^']+)' is a required property", error.message)
            if missing:
                field = field_name((*error.absolute_path, missing.group(1)))
        issues.append(Issue(relative, field, f"schema:{error.validator}", error.message))
    parts = PurePosixPath(relative).parts
    if isinstance(row, dict) and len(parts) == 4:
        identity, revision = row.get("id"), row.get("revision")
        if isinstance(identity, str) and type(revision) is int:
            expected = f"{identity}--{revision}.json"
            if parts[3] != expected:
                issues.append(Issue(relative, "$", "record-path",
                                    f"expected filename {expected}"))
    else:
        issues.append(Issue(relative, "$", "record-path",
                            "record must be directly below its kind directory"))
    return sorted(set(issues))


def scan(root, policy_root, *, changed=False, base="HEAD"):
    root = Path(root).resolve()
    if not root.is_dir():
        raise PreflightError(f"missing repository root: {root}")
    validators = load_policy(root, policy_root)
    paths = changed_paths(root, base) if changed else all_paths(root)
    issues = sorted({issue for relative in paths
                     for issue in scan_record(root, relative, validators)})
    return len(paths), issues


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path.cwd())
    parser.add_argument("--policy-root", type=Path,
                        default=os.environ.get("SCES_POLICY_ROOT"))
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--all", action="store_true", help="scan all source and claim records (default)")
    group.add_argument("--changed", action="store_true",
                       help="scan staged, unstaged, and untracked records relative to --base")
    parser.add_argument("--base", default="HEAD", help="commit for --changed (default: HEAD)")
    parser.add_argument("--json", action="store_true", help="emit a JSON result")
    args = parser.parse_args(argv)
    if args.policy_root is None:
        parser.error("set --policy-root or SCES_POLICY_ROOT to the pinned checkout")
    if not args.changed and args.base != "HEAD":
        parser.error("--base requires --changed")
    try:
        count, issues = scan(args.root, args.policy_root,
                             changed=args.changed, base=args.base)
    except (PreflightError, OSError, ValueError) as error:
        print(f"preflight setup error: {error}", file=sys.stderr)
        return 2
    if args.json:
        print(json.dumps({"scanned": count, "issues": [asdict(issue) for issue in issues]},
                         sort_keys=True, separators=(",", ":")))
    else:
        for issue in issues:
            print(f"{issue.path}:{issue.field}: {issue.code}: {issue.message}")
        print(f"SCES structural preflight: {count} records scanned, {len(issues)} issues")
    return 1 if issues else 0


if __name__ == "__main__":
    raise SystemExit(main())
