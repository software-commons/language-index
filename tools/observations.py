"""Validate scoped language measurements and export selected SCES observations."""

import argparse
from calendar import monthrange
from datetime import date
from decimal import Decimal
from hashlib import sha256
import json
from pathlib import Path, PurePosixPath
import sys

from jsonschema import Draft202012Validator, FormatChecker

TOOLS_DIR = Path(__file__).resolve().parent
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

from index import Index, encode, git, git_blob_id, git_blobs, read
from ontology import Ontology


CLASS_METHOD = {"observed": "direct-observation",
                "source-reported-observation": "source-reported",
                "source-reported-estimate": "source-reported",
                "derived-estimate": "derived"}


class ObservationError(ValueError):
    pass


def require(condition, message):
    if not condition:
        raise ObservationError(message)


def reference_path(root, kind, ref):
    return root / "sces" / "records" / kind / f"{ref['id']}--{ref['revision']}.json"


def key(ref):
    return ref["id"], ref["revision"]


def claim_value(row):
    return encode({name: value for name, value in row.items() if name != "claim"}).decode().removesuffix("\n")


def period_scope(row):
    period = row["period"]
    return (period["precision"] + ":" + period["start"].replace("-", ".") +
            ":" + period["end"].replace("-", "."))


def scope_token(identifier):
    """Canonically encode controlled ontology IDs in SCES scopes."""
    return identifier.replace("-", "_")


class ObservationRegistry:
    def __init__(self, root):
        self.root = Path(root).resolve()
        self.index = None
        self.ontology = Ontology(self.root)
        schema = read(self.root / "schemas/domain/observations-v1.schema.json")
        Draft202012Validator.check_schema(schema)
        self.validator = Draft202012Validator(schema, format_checker=FormatChecker())
        self.methods = {}
        directory = self.root / "research" / "methods"
        if directory.exists():
            require(directory.resolve() == directory and directory.is_dir(), "Linked method directory")
            for path in sorted(directory.iterdir()):
                require(path.is_file() and path.resolve() == path and path.suffix == ".json",
                        f"Unexpected method path: {path}")
                row = self._read_and_check(path, "method")
                identity = key(row)
                require(path.name == f"{row['id']}--{row['revision']}.json" and
                        identity not in self.methods, f"Misplaced or duplicate method: {path}")
                self._check_sources(row["source_refs"])
                if row["kind"] == "derived":
                    self._check_code(row)
                else:
                    require(not {"code_revision", "code_path", "code_sha256"} & row.keys(),
                            f"Non-derived method has code artifact fields: {path}")
                self.methods[identity] = row
        self.observations = {}
        directory = self.root / "registry" / "observations"
        if directory.exists():
            require(directory.resolve() == directory and directory.is_dir(), "Linked observation directory")
            for path in sorted(directory.rglob("*")):
                require(path.resolve() == path, f"Linked observation path: {path}")
                if path.is_dir():
                    continue
                require(path.suffix == ".json", f"Unexpected observation path: {path}")
                row = self._read_and_check(path, "observation")
                identifier = row["id"]
                expected = directory / identifier[:2] / f"{identifier}.json"
                require(path == expected and identifier not in self.observations,
                        f"Misplaced or duplicate observation: {path}")
                self.observations[identifier] = row
        if self.observations:
            self.index = Index(self.root)
        self._check_observations()

    def _read_and_check(self, path, record_type):
        row = read(path)
        errors = sorted(self.validator.iter_errors(row), key=lambda error: list(map(str, error.path)))
        require(not errors, f"Invalid {record_type} {path}: {errors[0].message if errors else ''}")
        require(row["record_type"] == record_type, f"Unexpected record kind at {path}")
        return row

    def _check_sources(self, refs):
        for ref in refs:
            path = reference_path(self.root, "source", ref)
            require(path.is_file() and path.resolve() == path and
                    all(read(path).get(field) == value for field, value in ref.items()),
                    f"Missing or misidentified SCES source: {ref}")

    def _check_code(self, method):
        require(all(name in method for name in
                    ("code_revision", "code_path", "code_sha256")),
                f"Derived method lacks exact code artifact: {method['id']}")
        text = method["code_path"]
        require(type(text) is str and "\\" not in text,
                f"Unsafe derived method code path: {method['id']}")
        relative = PurePosixPath(text)
        require(not relative.is_absolute() and ".." not in relative.parts and
                len(relative.parts) >= 2 and relative.parts[0] in {"research", "tools"},
                f"Unsafe derived method code path: {method['id']}")
        path = self.root.joinpath(*relative.parts)
        require(path.is_file() and path.resolve() == path,
                f"Missing or linked derived method code: {method['id']}")
        digest = method["code_sha256"]
        require(sha256(path.read_bytes()).hexdigest() == digest,
                f"Derived method code bytes differ: {method['id']}")
        revision = method["code_revision"]
        require(git(self.root, "cat-file", "-t", revision).strip() == b"commit",
                f"Derived method code revision is not a commit: {method['id']}")
        committed = git(self.root, "show", f"{revision}:{text}")
        require(sha256(committed).hexdigest() == digest,
                f"Derived method code revision differs: {method['id']}")

    def _check_observations(self):
        metrics = self.ontology.terms["metrics"]
        industries = self.ontology.terms["industries"]
        for row in self.observations.values():
            identifier = row["id"]
            subject = self.index.entities.get(row["subject"])
            require(subject is not None and subject["kind"] in {"language", "dialect", "edition"},
                    f"Unknown or unsuitable observation subject: {identifier}")
            if "edition" in row:
                edition = self.index.entities.get(row["edition"])
                require(edition is not None and edition["kind"] == "edition" and
                        any(edge["type"] == "edition-of" and edge["target"] == {"id": row["subject"]}
                            for edge in edition["relations"]),
                        f"Edition does not belong to observation subject: {identifier}")
            metric = metrics.get(row["metric"])
            require(metric is not None, f"Unknown observation metric: {identifier}")
            require(row["unit"] == metric["unit"], f"Metric unit mismatch: {identifier}")
            require(not metric["denominator_required"] or "denominator" in row,
                    f"Required denominator absent: {identifier}")
            if "industry" in row:
                require(row["industry"] in industries, f"Unknown industry term: {identifier}")
            if metric["family"] == "cooccurrence":
                other = self.index.entities.get(row.get("co_subject"))
                require(other is not None and other["kind"] in {"language", "dialect", "edition"} and
                        row["co_subject"] != row["subject"],
                        f"Co-occurrence needs a distinct canonical second language: {identifier}")
            else:
                require("co_subject" not in row,
                        f"Second language is only valid for co-occurrence: {identifier}")
            method = self.methods.get(key(row["method"]))
            require(method is not None and method["unit"] == row["unit"] and
                    method["kind"] == CLASS_METHOD[row["observation_class"]],
                    f"Missing or incompatible observation method: {identifier}")
            require(method["population"] == row["population"],
                    f"Method population mismatch: {identifier}")
            self._check_sources(row["source_refs"])
            require({key(ref) for ref in row["source_refs"]} <=
                    {key(ref) for ref in method["source_refs"]},
                    f"Observation source absent from method provenance: {identifier}")
            claim_path = reference_path(self.root, "claim", row["claim"])
            require(claim_path.is_file() and claim_path.resolve() == claim_path and
                    all(read(claim_path).get(field) == value for field, value in row["claim"].items()),
                    f"Missing or misidentified observation claim: {identifier}")
            period = row["period"]
            start, end = date.fromisoformat(period["start"]), date.fromisoformat(period["end"])
            require(start <= end,
                    f"Reversed observation period: {identifier}")
            if period["precision"] == "year":
                require((start.month, start.day) == (1, 1) and
                        (end.month, end.day) == (12, 31),
                        f"Year period needs whole-year bucket bounds: {identifier}")
            elif period["precision"] == "month":
                require(start.day == 1 and end.day == monthrange(end.year, end.month)[1],
                        f"Month period needs whole-month bucket bounds: {identifier}")
            value = Decimal(row["value"])
            if "uncertainty" in row and row["uncertainty"]["kind"] == "interval":
                uncertainty = row["uncertainty"]
                require(Decimal(uncertainty["lower"]) <= value <= Decimal(uncertainty["upper"]),
                        f"Uncertainty interval does not contain value: {identifier}")
            scope = self.observation_scope(row, method)
            require(all(name in scope for name in metric["required_scope"]),
                    f"Metric-required scope absent: {identifier}")
            if row["observation_class"] == "derived-estimate":
                require(row["input_observations"] and "code_revision" in method,
                        f"Derived estimate needs reproducible inputs and code revision: {identifier}")
            else:
                require(not row["input_observations"],
                        f"Non-derived observation cannot claim derived inputs: {identifier}")
            for input_id in row["input_observations"]:
                require(input_id in self.observations and input_id != identifier,
                        f"Missing or self-referential observation input: {identifier}")
        complete = set()
        for identifier in self.observations:
            active = set()
            stack = [(identifier, False)]
            while stack:
                current, exit_node = stack.pop()
                if exit_node:
                    active.remove(current)
                    complete.add(current)
                elif current not in complete:
                    require(current not in active, f"Cyclic observation derivation: {current}")
                    active.add(current)
                    stack.append((current, True))
                    stack.extend((parent, False) for parent in
                                 self.observations[current]["input_observations"] if parent not in complete)

    def observation_scope(self, row, method):
        scope = {"metric": scope_token(row["metric"]),
                 "method": method["id"] + ".r" + str(method["revision"]),
                 "period": period_scope(row), "population": row["population"],
                 "geography": row["geography"],
                 "observation-class": scope_token(row["observation_class"])}
        if "edition" in row:
            scope["edition"] = row["edition"]
        if "industry" in row:
            scope["industry"] = scope_token(row["industry"])
        if "co_subject" in row:
            scope["language-pair"] = ".".join(sorted((row["subject"], row["co_subject"])))
        for name, extra in (("method", method["scope"]), ("observation", row["scope"])):
            require(not scope.keys() & extra.keys(),
                    f"{name} scope conflicts with another observation dimension: {row['id']}")
            scope.update(extra)
        return scope

    def selected(self, report, claims):
        selected_by_id = {identifier: row for identifier, row in self.observations.items()
                          if key(row["claim"]) in claims}
        selected_claim_refs = [key(row["claim"]) for row in selected_by_id.values()]
        empirical_claim_refs = {identity for identity, item in claims.items()
                                if item["claim"]["predicate"] == "empirical-observation"}
        require(len(selected_claim_refs) == len(set(selected_claim_refs)) and
                set(selected_claim_refs) == empirical_claim_refs,
                "Selected empirical-observation claims need exactly one domain observation")
        if not selected_by_id:
            return []
        frozen_schemas = git_blobs(self.root, report["source_commit"], "schemas/domain")
        for schema_name in ("observations-v1.schema.json", "ontology-v1.schema.json"):
            name = f"schemas/domain/{schema_name}"
            require(frozen_schemas.get(name) == git_blob_id((self.root / name).read_bytes()),
                    f"Selected observation schema differs from frozen source: {name}")
        frozen = git_blobs(self.root, report["source_commit"], "registry/observations")
        frozen_methods = git_blobs(self.root, report["source_commit"], "research/methods")
        frozen_metrics = git_blobs(self.root, report["source_commit"], "ontology/v1/metrics")
        frozen_industries = git_blobs(self.root, report["source_commit"], "ontology/v1/industries")
        selected = []
        for identifier, row in sorted(selected_by_id.items()):
            item = claims[key(row["claim"])]
            claim = item["claim"]
            require(claim["subject"] == "e-" + row["subject"] and
                    claim["predicate"] == "empirical-observation" and
                    claim["value"] == claim_value(row),
                    f"Selected observation claim mismatch: {identifier}")
            method = self.methods[key(row["method"])]
            expected_scope = self.observation_scope(row, method)
            require(claim["scope"] == expected_scope,
                    f"Selected observation scope mismatch: {identifier}")
            method_name = f"research/methods/{method['id']}--{method['revision']}.json"
            require(frozen_methods.get(method_name) == git_blob_id((self.root / method_name).read_bytes()),
                    f"Selected method differs from frozen source: {identifier}")
            if method["kind"] == "derived":
                code_name = method["code_path"]
                frozen_code = git_blobs(self.root, report["source_commit"], code_name)
                require(frozen_code.get(code_name) == git_blob_id((self.root / code_name).read_bytes()),
                        f"Selected derived code differs from frozen source: {identifier}")
            metric_name = f"ontology/v1/metrics/{row['metric']}.json"
            require(frozen_metrics.get(metric_name) == git_blob_id((self.root / metric_name).read_bytes()),
                    f"Selected metric definition differs from frozen source: {identifier}")
            if "industry" in row:
                industry = row["industry"]
                while industry is not None:
                    industry_name = f"ontology/v1/industries/{industry}.json"
                    require(frozen_industries.get(industry_name) ==
                            git_blob_id((self.root / industry_name).read_bytes()),
                            f"Selected industry definition differs from frozen source: {identifier}")
                    industry = self.ontology.terms["industries"][industry].get("parent")
            source_keys = {key(dep["basis"]) for dep in item["dependencies"]
                           if dep["basis"]["kind"] == "source" and
                           dep["relation"] in {"support", "corroboration"}}
            require({key(ref) for ref in row["source_refs"]} <= source_keys,
                    f"Selected observation omits exact source dependency: {identifier}")
            require({key(ref) for ref in method["source_refs"]} <= source_keys,
                    f"Selected observation omits exact method source dependency: {identifier}")
            premises = {key(dep["basis"]) for dep in item["dependencies"]
                        if dep["relation"] == "premise" and dep["basis"]["kind"] == "claim"}
            for input_id in row["input_observations"]:
                require(input_id in selected_by_id and
                        key(selected_by_id[input_id]["claim"]) in premises,
                        f"Derived input lacks selected premise dependency: {identifier}")
            name = f"registry/observations/{identifier[:2]}/{identifier}.json"
            path = self.root / name
            require(frozen.get(name) == git_blob_id(path.read_bytes()),
                    f"Selected observation differs from frozen source: {identifier}")
            selected.append(row)
        return selected

    def validate_active_selection(self, policy):
        """Check selected empirical claims without writing a publication asset."""
        if self.index is None:
            self.index = Index(self.root)
        report, claims = self.index.qualified(policy)
        return len(self.selected(report, claims))

    def export(self, policy):
        if self.index is None:
            self.index = Index(self.root)
        report, claims = self.index.qualified(policy)
        require(report is not None, "No qualified release is selected")
        selected = self.selected(report, claims)
        require(selected, "No selected observations in the qualified release")
        return {"schema": "observations-v1", "release": report["release"],
                "source_commit": report["source_commit"],
                "selected_observations": selected, "provisional_observations":
                len(self.observations) - len(selected)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--policy", type=Path)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("validate")
    build = commands.add_parser("build")
    build.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        registry = ObservationRegistry(args.root)
        if args.command == "validate":
            output = {"valid": True, "methods": len(registry.methods),
                      "observations": len(registry.observations)}
            if args.policy is not None:
                output["selected_observations"] = registry.validate_active_selection(args.policy)
        else:
            require(args.policy is not None, "A qualified export requires --policy")
            target = args.output.resolve()
            directory = registry.root / "build"
            require(directory.resolve() == directory and target != directory and
                    target.is_relative_to(directory), "Write generated observations below build/")
            blob = encode(registry.export(args.policy))
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(blob)
            output = {"output": str(target), "sha256": sha256(blob).hexdigest()}
        sys.stdout.buffer.write(encode(output))
        return 0
    except (OSError, ValueError, TypeError, KeyError) as error:
        print(f"Language Index observations: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
