"""Validate and export the structural Language Index ontology catalog.

This catalog defines research questions. It does not qualify factual findings about
individual languages; those require selected SCES claims and a release decision.
"""

import argparse
from hashlib import sha256
import json
from pathlib import Path
import re
import sys

from jsonschema import Draft202012Validator


VERSION = "ontology-v1"
TERM_KINDS = ("features", "applications", "industries", "metrics")
SINGULAR = {"features": "feature", "applications": "application",
            "industries": "industry", "metrics": "metric"}
ID = re.compile(r"[a-z][a-z0-9]*(?:[.-][a-z0-9]+)*")
FEATURE_DOMAINS = {"lexical", "syntax", "data", "types", "control", "evaluation",
                   "abstraction", "state", "memory", "resource", "concurrency",
                   "parallelism", "correctness", "safety", "interop", "staging",
                   "query", "markup", "transform", "templating", "build",
                   "hardware", "shader", "modeling", "formal", "industrial"}


class OntologyError(ValueError):
    pass


def require(condition, message):
    if not condition:
        raise OntologyError(message)


def encode(value):
    return (json.dumps(value, sort_keys=True, ensure_ascii=False,
                       separators=(",", ":"), allow_nan=False) + "\n").encode("utf-8")


def unique(pairs):
    result = {}
    for key, value in pairs:
        require(key not in result, f"Duplicate JSON key: {key}")
        result[key] = value
    return result


def read(path):
    return json.loads(path.read_bytes().decode("utf-8"), object_pairs_hook=unique,
                      parse_constant=lambda value: require(False, f"Invalid number: {value}"))


def label(value):
    return type(value) is str and bool(value.strip())


def slug(value):
    return label(value) and bool(ID.fullmatch(value))


def strings(value, *, nonempty=False):
    return (type(value) is list and (not nonempty or bool(value)) and
            all(label(item) for item in value) and len(set(value)) == len(value))


class Ontology:
    def __init__(self, root):
        self.root = Path(root).resolve()
        self.directory = self.root / "ontology" / "v1"
        require(self.directory.is_dir() and self.directory.resolve() == self.directory,
                "Missing or linked ontology/v1 directory")
        schema_path = self.root / "schemas" / "domain" / "ontology-v1.schema.json"
        require(schema_path.is_file() and schema_path.resolve() == schema_path,
                "Missing or linked ontology-v1 schema")
        schema = read(schema_path)
        Draft202012Validator.check_schema(schema)
        self.validator = Draft202012Validator(schema)
        planes_path = self.directory / "planes.json"
        require(planes_path.is_file() and planes_path.resolve() == planes_path,
                "Missing or linked plane catalog")
        plane_catalog = read(planes_path)
        require(type(plane_catalog) is dict and set(plane_catalog) == {"version", "planes"} and
                plane_catalog["version"] == VERSION and type(plane_catalog["planes"]) is list and
                plane_catalog["planes"], "Invalid plane catalog")
        self._check_schema(plane_catalog, str(planes_path))
        self.planes = {}
        for plane in plane_catalog["planes"]:
            require(type(plane) is dict and set(plane) == {"id", "label", "definition"} and
                    slug(plane["id"]) and all(label(plane[key]) for key in ("label", "definition")) and
                    plane["id"] not in self.planes, "Invalid or duplicate assessment plane")
            self.planes[plane["id"]] = plane

        self.terms = {}
        for plural in TERM_KINDS:
            folder = self.directory / plural
            require(folder.is_dir() and folder.resolve() == folder,
                    f"Missing or linked ontology term directory: {plural}")
            records = {}
            for path in sorted(folder.iterdir()):
                require(path.is_file() and path.resolve() == path and path.suffix == ".json",
                        f"Unexpected ontology path: {path}")
                row = read(path)
                self._check_term(row, plural)
                self._check_schema(row, str(path))
                require(path.stem == row["id"] and row["id"] not in records,
                        f"Misplaced or duplicate ontology term: {path}")
                records[row["id"]] = row
            require(records, f"Empty ontology term directory: {plural}")
            self.terms[plural] = records
        self._check_links()

    def _check_schema(self, row, where):
        errors = sorted(self.validator.iter_errors(row),
                        key=lambda error: list(map(str, error.path)))
        require(not errors, f"Ontology schema rejected {where}: {errors[0].message if errors else ''}")

    def _check_term(self, row, plural):
        common = {"version", "kind", "id", "label", "definition"}
        require(type(row) is dict and common <= row.keys() and
                row["version"] == VERSION and row["kind"] == SINGULAR[plural] and
                slug(row["id"]) and label(row["label"]) and label(row["definition"]),
                f"Invalid {SINGULAR[plural]} definition")
        if plural == "features":
            required = common | {"domain", "assessment_question", "planes",
                                 "scope_requirements", "exclusions"}
            require(required <= row.keys() <= required | {"parent"} and
                    row["domain"] in FEATURE_DOMAINS and label(row["assessment_question"]) and
                    strings(row["planes"], nonempty=True) and
                    all(plane in self.planes for plane in row["planes"]) and
                    strings(row["scope_requirements"], nonempty=True) and
                    strings(row["exclusions"]), f"Invalid feature contract: {row['id']}")
        elif plural in {"applications", "industries"}:
            require(common <= row.keys() <= common | {"parent"},
                    f"Invalid {SINGULAR[plural]} contract: {row['id']}")
        else:
            required = common | {"family", "unit", "counted_object", "denominator",
                                 "denominator_required", "required_scope", "comparability"}
            require(set(row) == required and type(row["denominator_required"]) is bool and
                    all(label(row[key]) for key in
                    ("family", "unit", "counted_object", "denominator", "comparability")) and
                    strings(row["required_scope"], nonempty=True),
                    f"Invalid metric contract: {row['id']}")
        if "parent" in row:
            require(slug(row["parent"]) and row["parent"] != row["id"],
                    f"Invalid parent of {row['id']}")

    def _check_links(self):
        for plural in ("features", "applications", "industries"):
            records = self.terms[plural]
            for row in records.values():
                parent = row.get("parent")
                require(parent is None or parent in records,
                        f"Unknown {plural} parent of {row['id']}: {parent}")
            for identifier in records:
                seen = set()
                current = identifier
                while current is not None:
                    require(current not in seen, f"Cyclic {plural} parent chain: {identifier}")
                    seen.add(current)
                    current = records[current].get("parent")

    def export(self):
        return {"version": VERSION, "status": "structural-catalog-only",
                "planes": [self.planes[key] for key in sorted(self.planes)],
                "terms": {kind: [rows[key] for key in sorted(rows)]
                          for kind, rows in sorted(self.terms.items())}}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1])
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("validate")
    commands.add_parser("catalog")
    build = commands.add_parser("build")
    build.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    try:
        ontology = Ontology(args.root)
        blob = encode(ontology.export())
        if args.command == "build":
            target = args.output.resolve()
            directory = ontology.root / "build"
            require(directory.resolve() == directory and target != directory and
                    target.is_relative_to(directory), "Write generated ontology below build/")
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(blob)
            output = {"output": str(target), "sha256": sha256(blob).hexdigest(),
                      "status": "structural-catalog-only"}
        elif args.command == "catalog":
            output = ontology.export()
        else:
            output = {"valid": True, "version": VERSION,
                      "terms": {kind: len(rows) for kind, rows in sorted(ontology.terms.items())}}
        sys.stdout.buffer.write(encode(output))
        return 0
    except (OSError, ValueError, TypeError, KeyError) as error:
        print(f"Language Index ontology: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
